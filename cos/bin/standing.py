#!/usr/bin/env python3
"""cos merge-verified: merge each PR the human approved to merge when verified, at a later head once it is verified,
with no further question; or end that approval and tell the human why.

usage: cos merge-verified [--auto] [--dry-run]
       cos merge-verified --covers <H> <H'> [--base <ref>]

An approval is the human's `ledger decide <task> approve --kind ready --sha H --pr <url> --base <branch> --standing`
(cos decide --standing <id>@<whole head>, cos queue --serve's Merge when verified, the asker's question, each binding
the PR, base and head the human saw) on a PR whose URL is exactly https://github.com/<owner>/<repo>/pull/<n>
(human.pr_ref; any other is never judged) and whose repo is on the merge list in the state root its ledger is found
under (machine.json's merge_repos beside the ledger's path as named, never a symlink's target, human.merge_repos,
which never admits a Corgea repo; the ledger refuses one off it): the task's latest decision event with standing
true, live while its repo stays listed, the task is open and its PR reads open, until a standing-lapsed:<seq> note on
the task (ledger say), its merge's standing-merged:<seq> note or the human's later reject of the PR's ready or stalled
item (one naming another PR by human.pr_id aside) ends it. cos queue lists the task's PR as merging when verified
while it is live. For each ledger and each open task with a live one, at the head H' Restate last read on its PR
(PR.last), after fetching its head (pull/<n>/head) and base branch from GitHub's own repo
(https://github.com/<owner>/<repo>.git, never the lead's origin) into the verifier's own bare repo
(<state root>/.verify/<owner>/<repo>.git, as refs/cos/verify/<n>/head and base), B the base branch's tip it fetched:
  lapse  the task's pr not the PR approved (by human.pr_id: owner and repo in any case), its base not the one approved,
         H' not keeping the approval at H (survives), what H' lands on B holding an empty directory anywhere (git's
         squash drops one, and whether GitHub's keeps it is unverified), no check field, the check log at H' failed,
         of another command than that field (its # command: header) or of another head (its # sha: header), cos
         evidence --strict H' <url> B failing, which passes only on evidence at the whole of H' (a SHA short of it,
         of any length, fails) and a reviewer's answer (its independent review) at exactly that head and PR, or at
         an earlier head H' keeps against B, never the chief's review_waived, held= at H', open review threads or
         changes requested, the PR closed
  wait   the PR read stale or behind the fetched head, git's merge of H' with B conflicting (nothing lands until the
         lead merges B), after= on an open task whose PR has not merged or that names no task (- among them; one
         resolution, effects.open_rows', for the merger, cos queue and the chief), GitHub CONFLICTING or UNKNOWN,
         checks pending or failed, the review not done, the check log or the evidence not written at H' yet, cos
         evidence reading another head or PR, a git, gh or ledger call that failed (one stderr line; cos evidence's
         included), a fault of its own judging the task (an error it did not expect: one stderr line naming it, and
         the run exits 1), which waits that task alone, so the sweep goes on to the next
  merge  none of these, the PR ready, and, read again right before it in this order, GitHub (the PR open, ready and at
         H', in the repo approved, its base the one approved with its tip at B, a PR with no checks ready from
         Restate's no_checks_since at H' as the poller reads it, no merge queue on its base and neither GitHub's
         merge queue nor auto-merge holding the PR, a squash merge allowed, its review threads resolved on every
         page, read a page at a time while each page's cursor is new and at most THREAD_PAGES of them; a failed gh
         call or an answer with errors waits), the check log at H' (passing, of the check field and head judged), cos
         evidence --strict H' <url> B, run here alone when nothing else waits (with a wait it runs in the judgment,
         so a lapse wins; and here the two are judged before GitHub's readiness once GitHub reads H' and B, so their
         lapse wins over GitHub's wait), then the ledger last: its board, for the task's after as resolved, then the
         task's fields and history from one read (ledger show: the task open, its held, pr, after, worktree,
         evidence, check, model, harness, review_waived, mode and lead_conversation fields and its live approval,
         its repo still listed, as judged): nothing is read between that and cos decide's merge at H' by squash
         (--squash --match-head-commit H'). A change waits,
         but for another repo (a moved one), the PR closed or merged (one that reopens before Restate reads it
         closed lapses all the same), another base, an open review thread or changes requested, more review
         thread pages than it reads, a merge queue or auto-merge, a repo that allows no squash merge (a merge commit
         lands H''s merges of B as history, and a rebase replays its commits, so either can land other than git's
         merge of H' with B, which a squash lands alone), or a check log at H' now failed or of another head or
         command, or cos evidence failing, which lapse. Then, once GitHub reads the PR merged at H', a
         standing-merged:<seq> note on the task, an item for its lead (sent to its session as cos decide sends one)
         and one for the human, each naming H, H' and the method.
After the merge exits 0 GitHub is read once: a PR not merged at H' (its merge queue took it, say) lapses the approval
at once, saying "GitHub queued #<n> to merge at <H' sha7>; watch it or dequeue it": no run waits on it or submits it
again.
A lapse wins over a wait, but for a stale read, a head past it, a merge of H' with B that conflicts or a check log not
yet written. A lapse first writes its standing-lapsed:<seq>: why note, which ends the approval whatever fails next (a
failed write lapses nothing: the next run tries again), then asks the human, naming the approval's PR (key
standing-lapsed:<seq>), and notes standing-told:<seq>: once asked; a run that finds a lapse note with no told note asks
again, so a failed ask is retried and never merges, from the ledger alone, with no read of the PR or Restate down
(which judges nothing and exits 1). The PR returns to cos queue to decide, its row saying why until the human decides
that PR (human.pr_id; a decision of another PR on the task ends no lapse), read of it or not. A
wait notes what it waits on, standing-waits:<seq>@<H' sha7>: why (a failed call's why without its own words, which
change from run to run), only when that differs from the latest such note; cos queue and cos board show it. Evidence
and the check log are read, never rerun.

H' keeps the approval at H (survives) when H is in H', each commit on H''s first-parent line back to H is a merge of
two parents whose second is in B, and what H' lands on B (H''s own tree when H' holds B, else git merge-tree
--write-tree's merge of H' with B) is git's merge of H with B and nothing more (lands): no merge attribute (a
.gitattributes merge= driver, set, or unset, as the binary macro unsets it) committed in H, B or what lands applies to
a path H or H' does not hold as B does, since GitHub's merge reads those attributes and this judgment reads none
("a committed merge attribute changes git's merge; merge it yourself"); its root tree is git's merge's, each path it
conflicts on as what lands holds it (so no empty directory more or fewer, which no file shows); each path git merge-tree
--write-tree H B merges cleanly is in it as merge-tree writes it (blob and mode, no path more or fewer), and each it
reports conflicted is a text file (no NUL byte) of one regular mode (100644 or 100755) in H and B's one merge-base, H,
B and what lands, holding there both sides' line edits from that merge-base (git diff's histogram diff with no
context, as merge-tree aligns lines, each option that shapes a hunk pinned), which must not overlap: both editing one
base line, or both inserting at one place, overlaps, while edits to adjacent lines, which git calls a conflict, are
both applied in base order, but for a line left with no newline at its end followed by another. A merge of H with B
git conflicts on is judged so only while each message git merge-tree -z --messages reports is Auto-merging or a
CONFLICT (contents) in a file it reports conflicted: any other (a directory renamed to more than one place, a file one
side deleted, one both renamed) voids, beside a text conflict or alone, as does anything else, naming the path. So
the merges since H are judged by what they land together, never one at a time: a base change that a later base
commit reverts after the PR merged both lands nothing of its own. It is judged in a bare repo of the verifier's own:
no system, global or lead config, no hooks, no system attributes file, no info/attributes, attributes from the empty
tree, so nothing of the lead's picks a merge driver or shapes a diff; the merger's holds only what it fetched from
GitHub, which git hashed as it came. cos evidence takes a review at an earlier head by the same rule (--covers).

--covers runs that rule alone, from git alone (no restate-server, ledger or human check), in the repo of the current
directory, --base (a ref or oid, origin/HEAD unless given) as B: in a bare repo of its own, deleted after, whose
objects are that repo's; it prints keep: or void: and why, and exits 0 to keep, 1 to void, 2 on bad usage, a git
failure or a merge of H' with B that conflicts (one stderr line); it writes nothing in that repo. Bare, it acts and
prints each verdict; --auto (cos serve on the orchestrator, each minute, unless machine.json's auto_merge is off)
prints only what it did; --dry-run reads all a bare run reads, the reads right before the merge included, prints each
verdict and writes and merges nothing (no note, no ask), so anyone may run it (it still fetches each PR into the
verifier's repo, and runs cos evidence). Bare or --auto, it refuses unless the human runs it (human.py's check: no
agent marker, no agent CLI above it, a terminal); --auto, which cos serve runs with no terminal, skips the terminal
alone.

Open risk: GitHub's merge takes no base precondition, so a base branch that moves or is retargeted between the read
right before the merge and the merge itself lands on a base this run did not judge.

Runs under the system python3 (3.9); stdlib only.
"""
import argparse
import io
import json
import os
import re
import shlex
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
# Its note that the human was asked about a lapse: standing-told:<seq>: (a lapse note with none is asked again).
TOLD = "standing-told:"
PASSED = re.compile(r"# exit: 0 wall_seconds: [0-9]+")
# cos evidence's lines for a read that failed, not for evidence that fails: the next run reads again. It judges only a
# task the merger's own ledger read found open, so its "no open task" is a ledger read that failed too; "could not
# judge" is git failing on a review at an earlier head (--covers' exit 2).
UNREAD = re.compile(r": gh pr view \S+ failed$|: stale: evidence at |: no open task$|: independent review: could not "
                    r"judge ", re.M)
# cos evidence --strict's line for a head or PR other than the one it was asked to judge: GitHub's head moved, or the
# task names another PR, since this run judged them.
MOVED = re.compile(r"^cos-evidence: \S+: (?:head|pr): .*$", re.M)
# The PR as the poller reads it, read again right before the merge and after it, with its repo's merge method and
# whether it allows a squash merge, its base's merge queue and tip ($b, $q), whether GitHub's merge queue or auto-merge
# holds it, and where more review threads follow the page it reads: the same field as the fragment's, so the same
# page.
PR = ("query($o:String!,$r:String!,$n:Int!,$b:String!,$q:String!){repository(owner:$o,name:$r){"
      "viewerDefaultMergeMethod squashMergeAllowed mergeQueue(branch:$b){id} ref(qualifiedName:$q){target{oid}} "
      "pullRequest(number:$n){...pr isInMergeQueue autoMergeRequest{enabledAt} "
      "reviewThreads(first:100){pageInfo{hasNextPage endCursor}}}}}\n" + prstate.FRAGMENT)
# The PR's review threads after cursor $c, a page at a time, THREAD_PAGES at most after the first.
THREADS = ("query($o:String!,$r:String!,$n:Int!,$c:String!){repository(owner:$o,name:$r){pullRequest(number:$n){"
           "reviewThreads(first:100,after:$c){pageInfo{hasNextPage endCursor} nodes{isResolved}}}}}")
THREAD_PAGES = 10
OPENED = "a review opened threads or requested changes"
# The one merge method cos uses: a squash lands one commit, git's merge of H' with the base, where a merge commit lands
# the PR's merges of its base as history and a rebase replays its commits.
SQUASH = "squash"
# The empty tree, which a merge's attributes come from.
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
# The kinds of git merge-tree -z's messages that leave a merge to the line rule: an informational one, and a conflict in
# a file's lines.
AUTO, CONTENTS = b"Auto-merging", b"CONFLICT (contents)"
# The headers of cos check's log that name the head and the command it ran.
SHA, COMMAND = b"# sha: ", b"# command: "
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


def git(repo, *args, codes=(0,), timeout=effects.GIT_S, raw=False, input=None):
    """(git's exit code, its stdout: bytes when raw, else text, a byte not UTF-8 replaced) in repo: the repo --covers
    runs in (a path), with this process's environment, replace refs off; or a verifier's repo (its environment, from
    verifier or fetch), with that alone. input, bytes, is git's stdin (else none). Wait for an exit code not in
    codes."""
    where, env = ([], repo) if isinstance(repo, dict) else \
        (["-C", repo], dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_NO_REPLACE_OBJECTS="1"))
    try:
        done = subprocess.run(["git", *where, *args], capture_output=True, input=input,
                              stdin=None if input is not None else subprocess.DEVNULL, env=env, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Wait(f"git {args[0]} failed", exc) from None
    if done.returncode not in codes:
        err = " ".join(done.stderr.decode(errors="replace").split())
        raise Wait(f"git {args[0]} failed", err[-300:] or f"exit {done.returncode}")
    return done.returncode, done.stdout if raw else done.stdout.decode(errors="replace")


@contextmanager
def verifier(own=None, alternate=None):
    """The environment of a bare repo of the verifier's own to judge in: own, kept between runs (the merger's, holding
    what it fetched from GitHub alone), made on first use, else one made here and deleted after, whose objects are
    alternate's (objects/info/alternates: the repo --covers runs in). A lead's repo could name a merge driver (its
    info/attributes, its config's merge.<driver>) or shape a diff (diff.algorithm), and so resolve a conflict or move
    a line; here no system, global or lead config and no system attributes file is read, HOME is a directory of its
    own, the repo has no hooks or info/attributes (no template), and attributes come from the empty tree (git 2.42
    on), not from any tree's .gitattributes."""
    with tempfile.TemporaryDirectory(prefix="cos-verify-") as tmp:
        home, repo = Path(tmp, "home"), Path(own or Path(tmp, "repo.git"))
        home.mkdir()
        env = {"PATH": os.environ.get("PATH", os.defpath), "HOME": str(home), "GIT_CONFIG_NOSYSTEM": "1",
               "GIT_CONFIG_GLOBAL": os.devnull, "GIT_ATTR_NOSYSTEM": "1", "GIT_ATTR_SOURCE": EMPTY_TREE}
        if not (repo / "HEAD").exists():
            repo.parent.mkdir(parents=True, exist_ok=True)
            git(env, "init", "--quiet", "--bare", "--template=", str(repo))
        if alternate:
            (repo / "objects/info/alternates").write_text(alternate + "\n")
        yield dict(env, GIT_DIR=str(repo))


def fetch(v, ref, *refspecs):
    """Fetch refspecs into the verifier's repo v from GitHub's own repo of ref, the PR's (owner, repo, number):
    https://github.com/<owner>/<repo>.git (COS_GITHUB_URL in place of https://github.com, the tests' local repos),
    as the owner's gh account (cos-gh's git credential), with this process's environment but no git variable, no system
    or global config and no hooks."""
    o, r, _ = ref
    helper = " ".join(shlex.quote(x) for x in (str(HERE / "cos-gh"), f"https://github.com/{o}/{r}", "auth",
                                                "git-credential"))
    env = {k: x for k, x in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_DIR=v["GIT_DIR"], GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0",
               GIT_CONFIG_COUNT="2", GIT_CONFIG_KEY_0="core.hooksPath", GIT_CONFIG_VALUE_0=os.devnull,
               GIT_CONFIG_KEY_1="credential.helper", GIT_CONFIG_VALUE_1=f"!{helper}")
    git(env, "fetch", "--quiet", "--no-tags", "--no-write-fetch-head",
        f"{os.environ.get('COS_GITHUB_URL') or 'https://github.com'}/{o}/{r}.git", *refspecs, timeout=120)


def store(ledger, url):
    """The verifier's own bare repo of PR url's repo, beside the ledger directory ledger: what it fetched from GitHub
    alone, <state root>/.verify/<owner>/<repo>.git."""
    o, r, _ = human.pr_ref(url)
    return Path(ledger).parent / ".verify" / o.lower() / f"{r.lower()}.git"


def commits(ledger, url, s, head):
    """(lapse, wait or None, why, the base branch's tip it judged against) for whether the PR's head s["sha"], fetched
    with its base branch s["base"] from GitHub into the verifier's own repo beside the ledger
    (<state root>/.verify/<owner>/<repo>.git, refs/cos/verify/<n>/head and base), keeps the approval at head
    (survives) against that branch's tip as fetched: what GitHub's merge lands on; a lapse too when what it lands
    there holds an empty directory, which a squash may drop. Wait when git fails."""
    ref, sha, base = human.pr_ref(url), s["sha"], s["base"]
    to = f"refs/cos/verify/{ref[2]}"
    with verifier(store(ledger, url)) as v:
        fetch(v, ref, f"+refs/pull/{ref[2]}/head:{to}/head", f"+refs/heads/{base}:{to}/base")
        fetched, tip = git(v, "rev-parse", f"{to}/head", f"{to}/base")[1].split()
        if fetched != sha:
            return "wait", f"its PR's head is {fetched[:7]} now, past {sha[:7]}, its last read", tip
        why = survives(v, tip, head, sha, base)
        # What lands is git's merge (survives), but git's squash of it drops an empty directory, and whether GitHub's
        # keeps one is unverified: the empty tree's id anywhere under it.
        if not why and EMPTY_TREE in git(v, "ls-tree", "-r", "-t", "-z", "--object-only",
                                         landing(v, sha, tip, base))[1].split("\0"):
            why = "an empty directory may not survive the squash; merge it yourself"
    return ("lapse", why, tip) if why else (None, "", tip)


def survives(v, base, h, sha, name):
    """None when head sha keeps the human's approval at h, base the base commit (an oid; name, its name in why), judged
    in the verifier's repo v; else why not. It keeps it when h is in sha, each commit on sha's first-parent line back
    to h is a merge of two parents whose second is in base, and what sha lands on base is git's merge of h with base
    and nothing more (lands). Wait when git fails, or when git's merge of sha with base conflicts: nothing lands."""
    # A commit the repo does not hold is in no head: merge-base would fail on it (exit 128) rather than say so.
    missing, found = git(v, "rev-parse", "--verify", "--quiet", f"{h}^{{commit}}", codes=(0, 1))
    if missing or git(v, "merge-base", "--is-ancestor", found.strip(), sha, codes=(0, 1))[0]:
        return f"{h[:7]} is not in {sha[:7]}: its branch was rewritten"
    h, to, own = found.strip(), sha, []
    # The first-parent line, not the commits the base lacks: once the PR merges, the base holds its commits too.
    for row in git(v, "rev-list", "--first-parent", "--parents", f"{h}..{sha}")[1].splitlines():
        c, *parents = row.split()
        if len(parents) == 1:
            own.append(c)
        elif len(parents) != 2 or git(v, "merge-base", "--is-ancestor", parents[1], base, codes=(0, 1))[0]:
            return f"merge {c[:7]} merges something other than {name}"
        to = parents[0]
    if own:
        return f"its lead committed {own[-1][:7]}" + (f" and {len(own) - 1} more" if len(own) > 1 else "")
    if to != h:
        return f"{h[:7]} is not on {sha[:7]}'s first-parent line"
    return lands(v, landing(v, sha, base, name), h, base, sha, name)


def landing(v, sha, base, name):
    """What head sha lands on the base commit base (name, its name), in the verifier's repo v: sha itself once it
    holds base, else the tree of git's merge of the two. Wait when that merge conflicts: nothing lands."""
    if not git(v, "merge-base", "--is-ancestor", base, sha, codes=(0, 1))[0]:
        return sha
    code, out = git(v, "merge-tree", "--write-tree", "--no-messages", sha, base, codes=(0, 1))
    if code:
        raise Wait(f"git's merge of {sha[:7]} with {name} conflicts: nothing lands until it merges {name}")
    return out.split()[0]


def lands(v, tree, h, base, sha, name):
    """None when tree, what head sha lands on the base commit base (name, its name), is git's merge of the approved
    head h with base and nothing more, judged in the verifier's repo v; else why not, naming a path: no merge
    attribute committed in h, base or tree on a path the merge touches (attributed), each path git merges cleanly (git
    merge-tree) as git merges it, with no path more or fewer, each it conflicts on a regular text file of one mode in
    h and base's one merge-base, h, base and tree, holding both sides' line edits from that merge-base (merge_lines),
    and tree's root tree id that of git's merge, its conflicted paths' files taken from tree (so not even an empty
    directory more or fewer). A merge git conflicts on is judged only while each message merge-tree reports is
    Auto-merging or a conflict in the lines of files it reports conflicted: any other (a directory renamed to more than
    one place, a file one side deleted, one both renamed) leaves git no merge to match, beside a text conflict too."""
    code, out = git(v, "merge-tree", "--write-tree", "--name-only", "--messages", "-z", h, base, codes=(0, 1),
                    raw=True)
    at = f"landing {sha[:7]} on {name}"

    def say(path, why):
        return f"{at}: {shown(path)} {why}"
    # -z: the tree, each conflicted path, an empty field, then each message: its number of paths, those paths, its kind
    # and its text.
    fields, notes = out.split(b"\0"), []
    try:
        end = fields.index(b"", 1)
        merged, conflicted, rest = fields[0], fields[1:end], fields[end + 1:-1]
        while rest:
            n = int(rest[0])
            notes.append((rest[1:n + 1], rest[n + 1]))
            rest = rest[n + 3:]
    except (ValueError, IndexError):
        return f"{at}: git merge-tree's report of {h[:7]} with {name} could not be read"
    path = attributed(v, h, base, sha, tree)
    if path:
        return f"{at}: {shown(path)}: a committed merge attribute changes git's merge; merge it yourself"
    if code:
        for paths, kind in notes:
            if kind != AUTO and not (kind == CONTENTS and paths and set(paths) <= set(conflicted)):
                return say(paths[0] if paths else b"its tree",
                           f"is in a conflict git reports as {kind.decode(errors='replace')}")
        if not conflicted:
            return f"{at}: git's merge of {h[:7]} with {name} conflicts in no one file"
    want, got = entries(v, merged), entries(v, tree)
    for path in sorted(want.keys() | got.keys()):
        if path not in conflicted and want.get(path) != got.get(path):
            return say(path, f"is not as git merges {h[:7]} with {name}")
    why = conflicted and conflicts(v, h, base, name, conflicted, got, say)
    if why:
        return why
    # Every file as git merges it, the whole tree too: git's merge, the files it conflicts on as tree holds them.
    if git(v, "rev-parse", "--verify", f"{tree}^{{tree}}")[1].strip() != grafted(v, merged, conflicted, got):
        return f"{at}: its tree is not as git merges {h[:7]} with {name}, though every file is"
    return None


def attributed(v, h, base, sha, tree):
    """The first path (bytes) the merge touches, one h or sha does not hold as base does, that a merge attribute
    (gitattributes' merge: set, unset or a driver's name, as the binary macro unsets it) applies to by the
    .gitattributes committed in h, base or tree, read in the verifier's repo v; else None. The verifier reads
    attributes from the empty tree, but GitHub's merge reads the committed ones, which can merge other than git does
    here: a union driver keeps both sides of a conflict the line rule would join."""
    touched = set()
    for x in (h, sha):
        out = git(v, "diff-tree", "-r", "-z", "--name-only", "--no-renames", x, base, raw=True)[1]
        touched.update(p for p in out.split(b"\0") if p)
    found = set()
    for source in (h, base, tree) if touched else ():
        out = git(v, "check-attr", "-z", "--stdin", f"--source={source}", "merge", raw=True,
                  input=b"".join(p + b"\0" for p in sorted(touched)))[1].split(b"\0")
        # -z: each path, the attribute and its value, unspecified where none applies.
        found.update(path for path, value in zip(out[0::3], out[2::3]) if value != b"unspecified")
    return min(found) if found else None


def conflicts(v, h, base, name, conflicted, got, say):
    """None when each path in conflicted, those git's merge of h with base (name, its name) conflicts on, is in got,
    what lands (entries), as both sides' line edits from their one merge-base applied (merge_lines); else why not, by
    say."""
    # Two merge-bases (each side merged the other's earlier commit) leave no one base to merge lines from.
    bases = git(v, "merge-base", "--all", h, base, codes=(0, 1))[1].split()
    if len(bases) != 1:
        return say(conflicted[0], f"conflicts and {h[:7]} and {name} have {len(bases)} merge-bases")
    trees = [entries(v, x) for x in (bases[0], h, base)] + [got]
    for path in conflicted:
        found = [t.get(path) for t in trees]
        if None in found or len(set(mode for mode, _ in found)) > 1 or found[0][0] not in (b"100644", b"100755"):
            return say(path, "conflicts and is not a regular file of one mode in the merge-base, both sides and what "
                             "lands")
        ids = [oid.decode() for _, oid in found]
        start, ours, theirs, mine = (git(v, "cat-file", "blob", oid, raw=True)[1] for oid in ids)
        if any(b"\0" in text for text in (start, ours, theirs)):
            return say(path, "conflicts and is not text")
        both = merge_lines(start, edits(v, ids[0], ids[1]) + edits(v, ids[0], ids[2]))
        if both is None:
            return say(path, "conflicts where both sides change the same lines")
        # A line one side leaves with no newline at its end, then a line of the other's: joined, a line neither wrote.
        if any(not line.endswith(b"\n") for line in both[:-1]):
            return say(path, "conflicts where a line with no newline at its end would run into the next")
        if b"".join(both) != mine:
            return say(path, "is not both sides' changes applied to their merge-base")
    return None


def grafted(v, merged, conflicted, got):
    """The root tree id of merged, git merge-tree's tree, with each path in conflicted as got (entries of what lands)
    holds it, written in the verifier's repo v: each tree from such a path up to the root written again (git mktree),
    deepest first, in a loop, so a path at any depth is judged; every other entry as merged holds it, an empty
    directory too, which an index would drop. merged itself when nothing conflicted."""
    if not conflicted:
        return merged.decode()
    # Each directory a conflicted path is under, b"" the root: {name: [mode, type, id]} of its entries.
    dirs, written, conflicted = {}, {}, set(conflicted)
    for path in conflicted:
        while path:
            path = path.rpartition(b"/")[0]
            dirs[path] = {}
    # -r -t -z: each entry under merged, each tree too, <mode> <type> <id>\t<path>.
    for row in filter(None, git(v, "ls-tree", "-r", "-t", "-z", merged, raw=True)[1].split(b"\0")):
        meta, path = row.split(b"\t", 1)
        parent, _, name = path.rpartition(b"/")
        if parent in dirs:
            dirs[parent][name] = meta.split()
    # A directory's path is longer than its parent's: longest first writes each tree after the trees under it.
    for path in sorted(dirs, key=len, reverse=True):
        rows = []
        for name, (mode, kind, oid) in dirs[path].items():
            full = path + b"/" + name if path else name
            mode, oid = got[full] if full in conflicted else (mode, written.get(full, oid))
            rows.append(b"%s %s %s\t%s\0" % (mode, kind, oid, name))
        written[path] = git(v, "mktree", "-z", input=b"".join(rows), raw=True)[1].strip()
    return written[b""].decode()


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
    """None when cos check's log at sha in the worktree wt ran cmd, the task's check field (its # command: header), at
    sha (its # sha: header), and passed; else (lapse or wait, why), waiting while no log is written."""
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
    at = lines[0][len(SHA):].decode(errors="replace") if lines[0].startswith(SHA) else ""
    if at != sha:
        return "lapse", f"its check log at {sha[:7]} is for another head ({at[:7] or 'none'})"
    if not PASSED.fullmatch(lines[-1].decode("ascii", "replace")):
        return "lapse", f"its check failed at {sha[:7]} ({log})"
    return None


def verified(t, sha):
    """None when the task's check log for its check field (checked) passes at sha and its evidence file is written at
    sha or a SHA short of it; else (lapse or wait, why). cos evidence judges the evidence itself in the read right
    before the merge (evidenced), and fails one short of sha."""
    f = t["fields"]
    wt = f.get("worktree") or ""
    if not f.get("check"):
        return "lapse", "no check configured, so nothing verifies it"
    if not (wt and Path(wt).is_dir()):
        raise Wait(f"no worktree ({wt or 'none'}) to read its check log in")
    got = checked(wt, sha, f["check"])
    if got:
        return got
    ev = f.get("evidence") or ""
    try:
        at = json.loads((Path(wt) / ev).read_text()).get("sha") if ev else ""
    except (OSError, ValueError, AttributeError):
        at = ""
    # A SHA short of sha, of any length, is no stale file to wait on: cos evidence --strict lapses it.
    if not (isinstance(at, str) and at and sha.startswith(at)):
        return "wait", f"no evidence at {sha[:7]} yet"
    return None


def evidenced(ledger, t, sha, tip):
    """None when cos evidence --strict passes task t at sha, which takes a reviewer's answer (its independent review)
    and never the chief's review_waived (the human, not cos, merges on a waiver), judges exactly sha and the task's
    PR, and a review at an earlier head against tip, the base's tip the merger fetched. Else (lapse, why); Wait when
    cos evidence could not read the PR, the task or the repo, or read another head or PR."""
    # A review at an earlier head is judged in the verifier's repo, from what it fetched from GitHub, not the lead's.
    url = t["fields"]["pr"]
    ok, _, err = run(str(HERE / "cos-evidence"), "--strict", sha, url, tip, t["id"],
                     env=dict(os.environ, LEDGER_DIR=ledger, COS_VERIFY_REPO=str(store(ledger, url))), timeout=300)
    if ok:
        return None
    moved = MOVED.search(err)
    if moved:
        raise Wait("cos evidence read another head or PR than the one judged", moved[0])
    if UNREAD.search(err):
        raise Wait("cos evidence could not read the PR, the task or the repo", err.strip().splitlines()[-1])
    return "lapse", f"cos evidence fails at {sha[:7]}: {(err.strip().splitlines() or ['no output'])[0]}"


def pull(url, query, why, *args):
    """The repository in GitHub's answer to the GraphQL query ($o, $r and $n the owner, repo and number of PR url,
    exactly https://github.com/<owner>/<repo>/pull/<n>; args more of gh api graphql's fields), its pullRequest a dict;
    Wait, with why first, when gh fails or the answer holds errors: either may come with partial data, and none of it
    is read."""
    o, r, n = human.pr_ref(url)
    ok, out, err = run(str(HERE / "cos-gh"), url, "api", "graphql", "-f", f"o={o}", "-f", f"r={r}", "-F", f"n={n}",
                       "-f", f"query={query}", *args, timeout=60)
    try:
        data = json.loads(out)
        repo = data["data"]["repository"]
        if ok and "errors" not in data and isinstance(repo.get("pullRequest"), dict):
            return repo
    except (ValueError, KeyError, TypeError, AttributeError):
        pass
    raise Wait(why, (err or out).strip()[-300:] or "no output")


def read_pr(url, base, why):
    """GitHub's repository answer to PR (pull), its base the branch base."""
    return pull(url, PR, why, "-f", f"b={base}", "-f", f"q=refs/heads/{base}")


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
    return f"GitHub queued #{human.pr_ref(url)[2]} to merge at {sha[:7]}; watch it or dequeue it"


def threads(url, page):
    """OPENED when a review thread of PR url after its first page, whose pageInfo is page, is open, as one on the first
    page is; why the human checks them when more pages follow THREAD_PAGES of them; None once every page reads
    resolved. Wait when a page cannot be read, or when GitHub's pages do not advance (a cursor empty or given before):
    the sweep goes on to the next task."""
    seen = set()
    try:
        while page["hasNextPage"] is not False:
            cursor = page.get("endCursor")
            if not isinstance(cursor, str) or not cursor or cursor in seen:
                raise Wait("not merged: GitHub's review thread pages do not advance")
            if len(seen) == THREAD_PAGES:
                return "more review threads than cos reads; check them yourself"
            seen.add(cursor)
            got = pull(url, THREADS, "not merged: GitHub could not be read", "-f", f"c={cursor}")["pullRequest"]
            page = got["reviewThreads"]["pageInfo"]
            if not all(x.get("isResolved") for x in got["reviewThreads"]["nodes"]):
                return OPENED
    except (KeyError, TypeError, AttributeError):
        raise Wait("not merged: GitHub's answer is not a PR as asked") from None
    return None


def judge(ledger, t, after, d, s, objects, known):
    """(lapse, wait or merge, why, the base branch's tip it was judged against or None) for task t's approval d at its
    PR's last read s, after what it waits for (effects.open_rows' after: an open task whose PR has not merged, or a
    name no task has, else None), known the ledger's task ids; Wait when a read failed. cos evidence judges the
    evidence here only when the rest waits (a lapse wins over a wait), else in the read right before the merge."""
    f, sha = t["fields"], s["sha"]
    flags = s.get("flags") or []
    if human.pr_id(d.get("pr")) != human.pr_id(f["pr"]):
        return "lapse", f"the human approved {d.get('pr') or 'no PR'}, not this one", None
    raw = board.raw_last(objects, f["pr"])
    stale = prstate.stale(raw, time.time())
    if stale:
        # When it was read, not how long ago: the note of a wait changes only with what it waits on.
        return "wait", f"its PR read is stale ({stale if stale == 'never read' else 'read at ' + raw['read_at']})", None
    if s.get("state") == "CLOSED":
        return "lapse", "its PR was closed", None
    if review_queue.held(f, sha):
        return "lapse", f"its chief sent it back at {sha[:7]} (held)", None
    objected = objection(d, s)
    if objected:
        return "lapse", objected, None
    verdict, why, tip = commits(ledger, f["pr"], s, d["sha"])
    if verdict:
        return verdict, why, tip
    got = verified(t, sha)
    if got:
        return (*got, tip)
    if after:
        waits = f"after {after}, {'whose PR has not merged' if after in known else 'which names no task'}"
    elif s.get("mergeable") != "MERGEABLE":
        waits = f"GitHub reads it {s.get('mergeable') or 'UNKNOWN'}"
    elif not s.get("ready"):
        waits = f"not ready: checks {s['checks']['rollup']}, review {s.get('review') or 'NONE'}" \
            + (f", {'+'.join(flags)}" if flags else "")
    else:
        return "merge", f"verified at {sha[:7]}", tip
    return (*(evidenced(ledger, t, sha, tip) or ("wait", waits)), tip)


def recheck(ledger, env, t, after, d, s, objects, tip):
    """None, to merge by squash, when, read again right before the merge, GitHub, the check log, the evidence and then
    the ledger are as judge read them: GitHub's PR (in the repo approved, open, ready, at s["sha"], its base's tip at
    tip, no merge queue on its base, neither GitHub's merge queue nor auto-merge holding it, a squash merge allowed,
    every page of its review threads resolved), task t's check log at s["sha"] for the check field judged (checked),
    cos evidence at s["sha"] (evidenced), both before GitHub's open state and readiness once GitHub reads s["sha"] and
    tip, then the ledger last, the task's fields and history from one read (t's after as the board resolves it, its
    open state, its held, pr, after, worktree, evidence, check, model, harness, review_waived, mode and
    lead_conversation fields, and the live approval d that covers it). (lapse, why) when GitHub names the PR in another
    repo, reads it closed or merged, reads an objection to d (objection), holds it to merge later (queued), merges its
    base through a merge queue or allows no squash merge, a later page holds an open review thread or more pages than
    it reads (threads), or the check log or cos evidence now lapses it; else Wait."""
    f, url = t["fields"], t["fields"]["pr"]
    # Read whole, unlike the poller's read, which keeps the rest of an answer with a GraphQL error (on its review
    # threads, say).
    repo = read_pr(url, d["base"], "not merged: GitHub could not be read")
    pr = repo["pullRequest"]
    try:
        live, page = prstate.derive(pr), pr["reviewThreads"]["pageInfo"]
        method, at = str(repo["viewerDefaultMergeMethod"]).lower(), ((repo["ref"] or {}).get("target") or {})["oid"]
        squash = repo["squashMergeAllowed"]
    except (KeyError, TypeError, AttributeError, ValueError):
        raise Wait("not merged: GitHub's answer is not a PR as asked") from None
    # A PR with no checks reads ready as the poller reads it: from when Restate first read this head with none.
    prstate.no_checks(live, board.last(objects, url) or {}, time.time())
    # GitHub follows a moved repo's old name to its PR and names the repo it is in now, which the merge list and
    # Corgea's exclusion, judged on the task's URL, never saw.
    if review_queue.repo_of(live["url"]) != review_queue.repo_of(url):
        return "lapse", f"GitHub reads its PR as {live['url'] or 'no URL'}, in another repo than " \
                        f"{review_queue.repo_of(url)}, the one approved"
    # judge's closed-PR rule, here too: closed now lapses though the PR reopens before Restate reads it closed, and a
    # PR merged now was merged by another than this run.
    if live["state"] in ("CLOSED", "MERGED"):
        return "lapse", f"its PR was {live['state'].lower()}"
    objected = objection(d, live)
    if objected:
        return "lapse", objected
    # A merge GitHub will make later, which the human queued, or gh pr merge took on a run that died before its note.
    if pr.get("isInMergeQueue") or pr.get("autoMergeRequest"):
        return "lapse", queued(url, live["sha"])
    # cos never creates GitHub work that merges later, out of reach of a lapse.
    if repo.get("mergeQueue"):
        return "lapse", (f"its base {d['base']} merges through GitHub's merge queue, which cos never submits to; "
                         f"merge #{human.pr_ref(url)[2]} yourself")
    # A merge commit lands H''s merges of the base as history, and a rebase replays its commits: either can land other
    # than git's merge of H' with B judged here, which a squash lands alone.
    if squash is not True:
        method = "a merge commit" if method == "merge" else method
        return "lapse", f"the repo allows no squash merge, and cos merges by squash alone, never by {method}; merge " \
                        "it yourself"
    objected = threads(url, page)
    if objected:
        return "lapse", objected
    if at != tip:
        raise Wait(f"not merged: GitHub reads {d['base']} at {str(at)[:7] or 'none'}, not {tip[:7]}, which it was "
                   "judged against")
    unready = Wait(f"not merged: GitHub reads it {live['state']} at {live['sha'][:7]}, "
                   f"{'ready' if live['ready'] else 'not ready'}"
                   + (f" ({'+'.join(live['flags'])})" if live["flags"] else ""))
    if live["sha"] != s["sha"]:
        raise unready
    # At the head and base judged, a lapse wins over GitHub's readiness: the check log and the evidence first.
    got = checked(f.get("worktree") or "", s["sha"], f.get("check") or "")
    if got and got[0] == "wait":
        raise Wait(f"not merged: {got[1]}")
    if got:
        return got
    got = evidenced(ledger, t, s["sha"], tip)
    if got:
        return got
    if (live["state"], live["ready"]) != ("OPEN", True):
        raise unready
    # The ledger last, the task's fields and history from one read: nothing is read between it and the merge. The
    # board first, for what the task waits on, which other tasks' states give.
    found = effects.read_board(env)
    if found is None:
        raise Wait("not merged: the ledger read failed")
    gone = object()
    now = next((a for x, a, _, _ in effects.open_rows(found, board.reads(objects, found["tasks"]))
                if x.get("id") == t["id"]), gone)
    task = review_queue.show_task(t["id"], env)
    if task is None:
        raise Wait("not merged: its task's history could not be read")
    # Each field judge or cos evidence judged by: mode and lead_conversation pick the brief check's transcript.
    kept = lambda x: [(x.get("fields") or {}).get(k) for k in ("held", "pr", "after", "worktree", "evidence", "check",
                                                                 "model", "harness", "review_waived", "mode",
                                                                 "lead_conversation")]
    if now != after or task.get("state") in ("done", "dropped") or kept(task) != kept(t):
        raise Wait("not merged: its task changed since it was judged")
    if (review_queue.covering(ledger, task, task["history"]) or {}).get("seq") != d["seq"]:
        raise Wait("not merged: its standing approval changed since it was judged")
    return None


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


def untold(events):
    """(the task's latest standing approval, why it lapsed) while its lapse is noted (standing-lapsed:<seq>:), the
    human has not decided its PR since (review_queue.lapsed), and no run has asked the human about it (no
    standing-told:<seq>:); else None."""
    why, d = review_queue.lapsed(events), review_queue.latest_standing(events)
    if why is None or review_queue.noted(events, f"{TOLD}{d['seq']}:"):
        return None
    return d, why


def told(env, t, d, why):
    """Ask the human about the lapse of approval d on task t, why, naming d's PR (key standing-lapsed:<seq>, reusing
    an item still open), then note standing-told:<seq>: on t so no later run asks again: the text asked, or None when
    the ask failed (effects.ask's stderr line), which the next run asks again (untold)."""
    text = (f"{d.get('pr') or t['fields']['pr']}: your merge-when-verified approval at {d['sha'][:7]} lapsed: {why}; "
            "it is back in cos queue")
    if effects.ask("-", text, "human", f"{review_queue.LAPSED}{d['seq']}", env) is None:
        return None
    ok, _, err = run("ledger", "say", t["id"], f"{TOLD}{d['seq']}: the human was asked", "--as", ACTOR, env=env)
    if not ok:
        print(f"cos merge-verified: {t['id']}: ledger say failed, so the next run asks again: {err.strip()}",
              file=sys.stderr)
    return text


def lapse(env, t, d, sha, why, durable=True):
    """End approval d on task t at head sha: its standing-lapsed:<seq>: why note first, so no run merges on d whatever
    fails next, then the human asked (told). A note that cannot be written ends nothing (Wait: the next run tries
    again), but after a merge GitHub took (durable False), when nothing waits and the human is asked anyway. The line
    saying what it did."""
    url = t["fields"]["pr"]
    ok, _, err = run("ledger", "say", t["id"], f"{review_queue.LAPSED}{d['seq']}: {why}", "--as", ACTOR, env=env)
    if not ok and durable:
        raise Wait("ledger say failed, so nothing lapsed: the next run tries again", err.strip())
    done = f"lapsed {url} at {sha[:7]}: {why}" + ("" if ok else f"; ledger say failed: {err.strip()}")
    return done + ("" if told(env, t, d, why) else "; the human is not told yet: the next run asks")


def landed(url, base, sha):
    """Whether GitHub reads PR url, its base the branch base, merged at head sha; None when the read fails."""
    try:
        pr = read_pr(url, base, "")["pullRequest"]
    except Wait:
        return None
    return pr.get("state") == "MERGED" and pr.get("headRefOid") == sha


def act(ledger, env, t, d, s, verdict, why):
    """Lapse or merge task t's approval d at s by squash, a merge recorded only once GitHub reads the PR merged at
    s["sha"]. A merge GitHub took but has not made (its merge queue's, say) lapses d at once, so no run waits on it or
    submits it again. The line saying what it did."""
    url, head, sha, seq, method = t["fields"]["pr"], d["sha"][:7], s["sha"][:7], d["seq"], SQUASH
    if verdict == "lapse":
        return lapse(env, t, d, s["sha"], why)
    merged, said = review_queue.merge({"pr": url, "sha": s["sha"]}, method)
    if not merged:
        raise Wait("not merged: the merge failed", said)
    # gh pr merge exits 0 too when the branch's merge queue takes the PR, which may merge it later or evict it.
    done = landed(url, d["base"], s["sha"])
    if not done:
        return lapse(env, t, d, s["sha"], queued(url, s["sha"]) if done is False else
                     f"gh pr merge took #{human.pr_ref(url)[2]} at {sha}, and GitHub could not be read after it; "
                     "watch it or dequeue it", durable=False)
    key = f"{review_queue.MERGED}{seq}"
    text = f"cos merge-verified merged {url} at {sha} ({method}) on the human's approval at {head}"
    ok, _, err = run("ledger", "say", t["id"], f"{key}: {text}", "--as", ACTOR, env=env)
    tell(ledger, env, t, text, f"{key}:lead")
    effects.ask("-", text, "human", key, env)
    return f"merged {url} at {sha} ({method})" + ("" if ok else f"; ledger say failed: {err.strip()}")


def covers(h, head, base):
    """cos merge-verified --covers: keep (0) or void (1), printed with why, as survives judges head against the
    approval at h in the repo here, base a ref or oid; 2 when git fails, or git's merge of head with base conflicts,
    with one stderr line."""
    try:
        sha, oid = (git(".", "rev-parse", "--verify", f"{x}^{{commit}}")[1].strip() for x in (head, base))
        objects = git(".", "rev-parse", "--path-format=absolute", "--git-path", "objects")[1].strip()
        with verifier(alternate=objects) as v:
            why = survives(v, oid, h, sha, base)
    except Wait as exc:
        print(f"cos merge-verified --covers: {exc}", file=sys.stderr)
        return 2
    print(f"void: {why}" if why else f"keep: {sha[:7]} keeps the approval at {h[:7]}")
    return 1 if why else 0


def main(argv):
    p = argparse.ArgumentParser(prog="cos merge-verified", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--auto", action="store_true", help="print only what it did (cos serve)")
    p.add_argument("--dry-run", action="store_true",
                   help="read all a run reads and print each verdict; write and merge nothing; anyone may run it")
    p.add_argument("--covers", nargs=2, metavar=("H", "HEAD"),
                   help="keep (exit 0) or void (1) the approval at H for HEAD in this directory's repo, with why; 2 "
                        "when git fails or HEAD's merge with the base conflicts; git alone, writing nothing")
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
    code = 0
    try:
        objects = board.read()
    except ingress.Error as exc:
        # Nothing is judged, but a lapse whose ask failed is asked again from the ledger alone.
        print(f"cos merge-verified: restate unreachable, nothing merged: {exc}", file=sys.stderr)
        objects, code = None, 1
    for ledger in effects.ledgers()[1]:
        env, name = dict(os.environ, LEDGER_DIR=ledger), Path(ledger).name
        found = effects.read_board(env)
        if found is None:
            print(f"cos merge-verified: {name}: ledger read failed", file=sys.stderr)
            code = 1
            continue
        prs, known = board.reads(objects or {}, found["tasks"]), {x.get("id") for x in found["tasks"]}
        for t, after, _, _ in effects.open_rows(found, prs):
            url = (t.get("fields") or {}).get("pr")
            if not human.pr_ref(url):
                continue
            s = review_queue.matched(prs.get(t["id"]), url)
            where = f"{name} {t['id']} {url}"
            events = review_queue.history(t["id"], env)
            if events is None:
                # Unread is not empty: an approval in it may rule out the one the board alone shows.
                print(f"cos merge-verified: {where}: wait: its task's history could not be read", file=sys.stderr)
                continue
            d = review_queue.covering(ledger, t, events)
            if d is None:
                # A lapse noted while the human's ask failed: asked again, never merged on, read of its PR or not.
                pending = None if a.dry_run else untold(events)
                text = pending and told(env, t, *pending)
                if text:
                    print(f"{where}: told the human: {text}")
                continue
            # Judged only on a good read of its PR. A PR merged without a standing-merged note on d is the human's or
            # GitHub's merge, not d's.
            if objects is None or s.get("state") not in prstate.PR_STATES or s["state"] == "MERGED" \
                    or review_queue.noted(events, f"{review_queue.MERGED}{d['seq']}:"):
                continue
            try:
                verdict, why, tip = judge(ledger, t, after, d, s, objects, known)
                if verdict == "merge":
                    verdict, why = recheck(ledger, env, t, after, d, s, objects, tip) or (verdict, why)
                if a.dry_run or verdict == "wait":
                    if not a.auto or a.dry_run:
                        print(f"{where}: {verdict}: {why}")
                else:
                    print(f"{where}: {act(ledger, env, t, d, s, verdict, why)}")
                    continue
            except Wait as exc:
                print(f"cos merge-verified: {where}: wait: {exc}", file=sys.stderr)
                why = exc.why
            except Exception as exc:
                # A fault of its own judging one task (an answer of git's it cannot read, say) waits that task alone:
                # nothing merges on it, and the sweep goes on to the next.
                print(f"cos merge-verified: {where}: wait: {type(exc).__name__}: {exc}", file=sys.stderr)
                why, code = f"an error in cos merge-verified ({type(exc).__name__})", 1
            failed = None if a.dry_run else note(env, t, d, s["sha"], why, events)
            if failed:
                print(f"cos merge-verified: {where}: {failed}", file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
