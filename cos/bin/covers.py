#!/usr/bin/env python3
"""covers: whether a later head H' keeps what was judged at an earlier head H, from git alone: cos evidence takes an
independent review at H for the PR's head H' by this rule.

usage: covers.py <H> <H'> [--base <ref>]

H' keeps H (survives) when H is in H', each commit on H''s first-parent line back to H is a merge of two parents whose
second is in B, and what H' lands on B (H''s own tree when H' holds B, else git merge-tree --write-tree's merge of H'
with B) is git's merge of H with B and nothing more (lands): no merge attribute (a .gitattributes merge= driver, set,
or unset, as the binary macro unsets it) committed in H, B or what lands applies to a path H or H' does not hold as B
does, since GitHub's merge reads those attributes and this judgment reads none ("a committed merge attribute changes
git's merge; merge it yourself"); its root tree is git's merge's, each path it conflicts on as what lands holds it (so
no empty directory more or fewer, which no file shows); each path git merge-tree --write-tree H B merges cleanly is in
it as merge-tree writes it (blob and mode, no path more or fewer), and each it reports conflicted is a text file (no
NUL byte) of one regular mode (100644 or 100755) in H and B's one merge-base, H, B and what lands, holding there both
sides' line edits from that merge-base (git diff's histogram diff with no context, as merge-tree aligns lines, each
option that shapes a hunk pinned), which must not overlap: both editing one base line, or both inserting at one place,
overlaps, while edits to adjacent lines, which git calls a conflict, are both applied in base order, but for a line
left with no newline at its end followed by another. A merge of H with B git conflicts on is judged so only while each
message git merge-tree -z --messages reports is Auto-merging or a CONFLICT (contents) in a file it reports conflicted:
any other (a directory renamed to more than one place, a file one side deleted, one both renamed) voids, beside a text
conflict or alone, as does anything else, naming the path. So the merges since H are judged by what they land
together, never one at a time: a base change that a later base commit reverts after the PR merged both lands nothing
of its own.

It runs in the repo of the current directory, --base (a ref or oid, origin/HEAD unless given) as B, from
git alone (no restate-server, ledger or human check), in a bare repo of its own, deleted after, whose objects are that
repo's: no system, global or lead config, no hooks, no system attributes file, no info/attributes, attributes from the
empty tree, so nothing of the lead's picks a merge driver or shapes a diff. It prints keep: or void: and why, and exits
0 to keep, 1 to void, 2 on bad usage, a git failure or a merge of H' with B that conflicts (one stderr line); it writes
nothing in that repo.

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
from contextlib import contextmanager
from pathlib import Path

import effects

# The empty tree, which a merge's attributes come from.
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
# The kinds of git merge-tree -z's messages that leave a merge to the line rule: an informational one, and a conflict in
# a file's lines.
AUTO, CONTENTS = b"Auto-merging", b"CONFLICT (contents)"
# A hunk header of git diff --unified=0, @@ -<start>[,<count>] +...: where it sits in the old text and how many of
# its lines it removes (1 when it names no count).
HUNK = re.compile(rb"@@ -(\d+)(?:,(\d+))? ")


class Wait(Exception):
    """A git call that failed, or a merge of the later head with the base that conflicts: no verdict. why, what
    failed; detail, the call's own words."""

    def __init__(self, why, detail=None):
        super().__init__(why if detail is None else f"{why}: {detail}")
        self.why = why


def git(repo, *args, codes=(0,), timeout=effects.GIT_S, raw=False, input=None):
    """(git's exit code, its stdout: bytes when raw, else text, a byte not UTF-8 replaced) in repo: the repo covers
    runs in (a path), with this process's environment, replace refs off; or a verifier's repo (its environment, from
    verifier), with that alone. input, bytes, is git's stdin (else none). Wait for an exit code not in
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
    """The environment of a bare repo of the verifier's own to judge in: own, kept between runs, made on first use,
    else one made here and deleted after, whose objects are alternate's (objects/info/alternates: the repo covers runs
    in). A lead's repo could name a merge driver (its info/attributes, its config's merge.<driver>) or shape a diff
    (diff.algorithm), and so resolve a conflict or move a line; here no system, global or lead config and no system attributes file is read, HOME is a directory of its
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


def survives(v, base, h, sha, name):
    """None when head sha keeps the approval at h, base the base commit (an oid; name, its name in why), judged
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


def covers(h, head, base):
    """keep (0) or void (1), printed with why, as survives judges head against the
    approval at h in the repo here, base a ref or oid; 2 when git fails, or git's merge of head with base conflicts,
    with one stderr line."""
    try:
        sha, oid = (git(".", "rev-parse", "--verify", f"{x}^{{commit}}")[1].strip() for x in (head, base))
        objects = git(".", "rev-parse", "--path-format=absolute", "--git-path", "objects")[1].strip()
        with verifier(alternate=objects) as v:
            why = survives(v, oid, h, sha, base)
    except Wait as exc:
        print(f"covers.py: {exc}", file=sys.stderr)
        return 2
    print(f"void: {why}" if why else f"keep: {sha[:7]} keeps the approval at {h[:7]}")
    return 1 if why else 0


def main(argv):
    p = argparse.ArgumentParser(prog="covers.py", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("h", metavar="H", help="the earlier head, as judged")
    p.add_argument("head", metavar="HEAD", help="the later head")
    p.add_argument("--base", default="origin/HEAD", help="the base, a ref or oid (default origin/HEAD)")
    a = p.parse_args(argv)
    return covers(a.h, a.head, a.base)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
