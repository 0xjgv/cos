#!/usr/bin/env python3
"""cos flag <ledger|repo> "<issue>" [--evidence <path>]... [--key <key>]: any agent on this machine files a defect it
found in another repo's code, cos's own included, as an open inbox item for that repo's chief, and rings that chief at
its live Reason address.

cos flag <ledger|repo> "<idea>" --idea [--problem "<what you observed>"] [--evidence <path>]...: files an improvement
idea for that repo in its suggestion box instead (ledger ask - --to ideas --as flag), keyed idea:<hash of the ledger,
the sender's <ledger>/<task>, the idea and its evidence paths>, and rings no one: the weekly cos distill folds and ranks
the box and asks the human about the top ideas (ideas.py). An idea with neither --problem nor --evidence, or --problem
without --idea, is refused (exit 2): the box takes what an agent observed, not a wish. So are an idea with --key, whose
key would hide a later filing's source and evidence, a --problem of more than one line, an idea with a line starting
problem: or evidence: , which parse would read as its problem or evidence, and an idea whose text parse would not read
back as written (a newline in its sender's repo path, say), which the triage would skip.

The target, first hit wins: a repo directory, for the ledger whose chief.json cwd shares its main checkout, else none; a ledger
under the state root by name; cos-<target>; owner/repo or a GitHub URL, for the ledger whose chief's origin it is.
Several ledgers for one repo, or none, is refused (exit 2): a ledger lives on its chief's machine. So is an empty
issue, or an evidence path that does not exist or, made absolute, holds a newline, which parse would read as the end of
the evidence.

The item (ledger ask - --to driver --as flag) names the sender: its ledger, LEDGER_AS, conversation, repo, branch and
commit (sender; parse reads it back), then the problem and each evidence path, made absolute. Its key is --key, else
flag:<hash of the ledger and the issue>, so the same issue flagged again, by anyone, finds the open item: that is not
rung again. A new item rings the ledger's live chief (review_queue.send_chief); with none it waits in the inbox, which
the chief reads at its next start.
Exits 0 once the item is written or found, 1 when the ledger refuses it.

Runs under the system python3 (3.9); stdlib only."""
import argparse
import hashlib
import json
import os
import re
import shlex
import sys
from pathlib import Path

import claim
import effects
import identities

USAGE = ('usage: cos flag <ledger|repo> "<issue>" [--evidence <path>]... [--key <key>]\n'
         '       cos flag <ledger|repo> "<idea>" --idea [--problem "<what you observed>"] [--evidence <path>]...')
# What sender writes first: <word> from <who> (<conversation>) in <repo> @ <branch> <sha7>: <the issue>.
HEADER = re.compile(r"(FLAG|IDEA) from (.+?) \(([^()]*)\) in (.+?) @ (\S+) (\S+): ")


def chief_cwd(ledger):
    try:
        cwd = json.loads((Path(ledger) / "chief.json").read_text()).get("cwd")
    except (OSError, ValueError, AttributeError):
        return None
    return cwd if isinstance(cwd, str) and os.path.isdir(cwd) else None


def resolve(target):
    """(the ledger directory target names, None), or (None, why not)."""
    root, dirs = effects.ledgers()
    names = {Path(d).name: d for d in dirs}
    cwds = {d: chief_cwd(d) for d in dirs}
    # A repo on disk is the most explicit target: it names its own ledger or none, never one it shares a name with.
    main = effects.main_checkout(target) if os.path.isdir(target) else None
    found = [d for d, cwd in cwds.items() if main and cwd and effects.main_checkout(cwd) == main]
    for name in () if main else (target, f"cos-{target}"):
        if name in names:
            return names[name], None
    if not found and not main:
        m = claim.GITHUB.search(target)
        repo = (f"{m[1]}/{m[2]}" if m else target).lower()
        found = [d for d, cwd in cwds.items() if cwd and claim.github_repo(cwd, "origin") == repo] \
            if claim.REPO.fullmatch(repo) else []
    if len(found) == 1:
        return found[0], None
    if found:
        return None, f"{target} is the repo of {len(found)} ledgers, {', '.join(Path(d).name for d in found)}: name one"
    return None, (f"no ledger for {target} on this machine ({root}); a ledger lives on its chief's machine, so run cos "
                  f"flag there or message its chief over Reason. Ledgers here: {', '.join(names) or 'none'}")


def sender(word):
    """(who: <ledger>/<task>, the item's first words: <word> from <who> (<conversation>) in <repo> @ <branch> <sha7>)."""
    ledger, here = os.environ.get("LEDGER_DIR"), os.getcwd()
    who = f"{Path(ledger).name if ledger else '-'}/{os.environ.get('LEDGER_AS') or '-'}"
    top = claim.git(here, "rev-parse", "--show-toplevel") or here
    branch = claim.git(here, "branch", "--show-current") or "-"
    sha = claim.git(here, "rev-parse", "--short=7", "HEAD") or "-"
    return who, f"{word} from {who} ({identities.current() or '-'}) in {top} @ {branch} {sha}"


def normal(issue):
    """An issue's words as its key and the triage compare them, whatever their case and spacing."""
    return " ".join(issue.lower().split())


def parse(text):
    """An item's text as main wrote it: {word, who, conversation, repo, branch, sha, issue, problem, evidence (the
    paths)}, else None."""
    m = HEADER.match(text) if isinstance(text, str) else None
    if not m:
        return None
    body, problem, evidence = text[m.end():], "", []
    if "\nevidence: " in body:
        body, _, line = body.rpartition("\nevidence: ")
        try:
            evidence = shlex.split(line)
        except ValueError:
            evidence = [line]
    if "\nproblem: " in body:
        body, _, problem = body.rpartition("\nproblem: ")
    return dict(zip(("word", "who", "conversation", "repo", "branch", "sha"), m.groups()), issue=body,
                problem=problem, evidence=evidence)


def ring(ledger, n, text):
    """The line to print for new item #n once text is given to the ledger's live chief: whether it was reached.
    `cos tell` rings with it too."""
    import review_queue  # here, not at the top: only a new item rings, and review_queue imports most of cos/bin
    name = Path(ledger).name
    reached, _ = review_queue.send_chief(ledger, text)
    return f"filed #{n} in {name}; " + ("rang its chief" if reached else f"no live chief reached, so it waits in "
                                        f"{name}'s inbox, which its chief reads at its next start")


def main(argv):
    p = argparse.ArgumentParser(prog="cos flag", usage=USAGE[len("usage: "):], add_help=False)
    p.add_argument("target")
    p.add_argument("issue")
    p.add_argument("--evidence", action="append", default=[])
    p.add_argument("--key")
    p.add_argument("--idea", action="store_true")
    p.add_argument("--problem")
    a = p.parse_args(argv)
    issue, problem = a.issue.strip(), (a.problem or "").strip()
    missing = [e for e in a.evidence if not os.path.exists(e)]
    paths = [os.path.abspath(e) for e in a.evidence]
    refused = ("no issue given" if not issue else f"no such evidence: {', '.join(missing)}" if missing
               else "an evidence path may not hold a newline" if any("\n" in e for e in paths)
               else "--problem goes with --idea" if a.problem is not None and not a.idea
               else "--key goes with a flag, not --idea: an idea's key holds its sender and evidence"
               if a.idea and a.key is not None
               else "an idea needs --problem or --evidence: what you observed, not a wish"
               if a.idea and not problem and not a.evidence
               # parse would read a line of either as the problem or evidence line the text ends with.
               else "--problem takes one line" if "\n" in problem
               else "no line of an idea may start with problem: or evidence: , which mark its other lines"
               if a.idea and re.search(r"^(problem|evidence): ", issue, re.M) else None)
    if refused:
        print(f"cos flag: {refused}", file=sys.stderr)
        return 2
    ledger, why = resolve(a.target)
    if why:
        print(f"cos flag: {why}", file=sys.stderr)
        return 2
    name = Path(ledger).name
    word, to = ("IDEA", "ideas") if a.idea else ("FLAG", "driver")
    who, head = sender(word)
    text = f"{head}: {issue}" + (f"\nproblem: {problem}" if problem else "") + \
        (f"\nevidence: {' '.join(shlex.quote(p) for p in paths)}" if paths else "")
    if a.idea:
        back = parse(text) or {}
        differ = [f for f, v in dict(word=word, who=who, issue=issue, problem=problem, evidence=paths).items()
                  if back.get(f) != v]
        if differ:
            print(f"cos flag: the triage would not read this idea back as written ({', '.join(differ)} would "
                  f"differ): does {head!r} hold a newline?", file=sys.stderr)
            return 2
    # An idea's key holds its sender and evidence too: the same idea from another source, or with a path it did not
    # have, is an item of its own, which the triage counts as a source or reads as new evidence.
    hashed = [name, *([who, *sorted(set(paths))] if a.idea else []), normal(issue)]
    key = a.key or f"{word.lower()}:" + hashlib.sha256("\n".join(hashed).encode()).hexdigest()[:16]
    ok, out, err = effects.run("ledger", "ask", "-", text, "--to", to, "--as", "flag", "--json", "--key", key,
                               env=dict(os.environ, LEDGER_DIR=ledger))
    if not ok:
        print(f"cos flag: ledger ask in {name} failed: {err.strip()}", file=sys.stderr)
        return 1
    item = json.loads(out)
    if item.get("existing"):
        print(f"#{item['seq']} already in {name}'s suggestion box (key {key})" if a.idea
              else f"#{item['seq']} already open in {name} (key {key}); not rung again")
        return 0
    if a.idea:
        print(f"filed idea #{item['seq']} in {name}; no ring: the weekly triage (cos distill) reads it")
        return 0
    n, line = item["seq"], issue.splitlines()[0]
    line = line if len(line) <= 200 else line[:197] + "..."
    print(ring(ledger, n, f"FLAG #{n} in {name} from {who}: {line}. Read it with `ledger show #{n}`; triage, then "
                          f"`ledger answer {n} \"<what you did>\"`."))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
