#!/usr/bin/env python3
"""cos handoff <brief> [--repo <dir>] [--evidence <path>]...: a session outside any lead (a thread) hands a brief it
wrote to its repo's chief, as one request on the repo's ledger, and rings that chief at its live Reason address.
cos handoff --where <name> [--repo <dir>] prints where to write that brief and its evidence first.

The ledger: the one whose chief.json cwd shares --repo's main checkout (default: the current directory), as `cos flag`
resolves a directory, whatever LEDGER_DIR says. --where prints `brief: <ledger>/briefs/<name>.md`,
`evidence: <ledger>/briefs/evidence/<name>/` and spec.py's template, and writes nothing; <name> is a plain file name.

Refused before any write (exit 2): --repo that is no git repo, or whose main checkout git cannot read; a repo several
ledgers share; a brief or evidence path that is missing, holds a newline or no UTF-8 or, made real, lies outside
<ledger>/briefs/; a brief not directly in <ledger>/briefs/, since its stem keys the request; no evidence (default:
<ledger>/briefs/evidence/<brief stem>/ when it exists); a brief out of spec.py's shape, with spec.py's own lines and
template. A repo with no ledger here exits 3 with one line on stdout, so the thread builds the change itself.
Then it runs cos overlap's lookup (overlap.overlaps()) on the brief's `files:` line, leaving out the open task whose
brief is this one, and prints each line as `overlap: <line>`. A hit never refuses: the chief answers it at cos start.
A lookup that fails, or leaves work out, warns on stderr and goes into the request as `overlap: lookup failed: <why>`.

The request (ledger request --as handoff), each path made real, absolute and shell-quoted, the sender named as cos flag names one:
  HANDOFF <stem> from <who> (<conversation>) in <repo> @ <branch> <sha7>: start a lead from the brief <path>
  evidence: <path> ...
  overlap: <line>, one per hit, else overlap: none
Its key is handoff:<brief stem>, or handoff:<hash of the stem> for a stem past 112 characters or holding one a ledger
key may not, so a second run finds that request, open or closed, and rings no one. A new request rings the ledger's
live chief (review_queue.send_chief); with none it waits on the ledger's board for its chief's next start.
It cannot tell whether the human asked for the hand-off: the handoff skill carries that rule.
Exits 0 once the request is filed or found, 1 when the ledger refuses it, 2 when refused, 3 with no ledger for the repo
on this machine.

Runs under the system python3 (3.9); stdlib only."""
import argparse
import hashlib
import json
import os
import re
import shlex
import sys
from pathlib import Path

import effects
import flag
import overlap
import spec

USAGE = """usage: cos handoff <brief> [--repo <dir>] [--evidence <path>]...
       cos handoff --where <name> [--repo <dir>]"""
# The characters a ledger key may hold (cos/ledger/cli.py KEY), and the longest stem kept whole in one.
KEY_CHARS, STEM_MAX = re.compile(r"[A-Za-z0-9._:/@#+=-]+"), 112


def refuse(*lines):
    print(*[f"cos handoff: {line}" for line in lines], sep="\n", file=sys.stderr)
    return 2


def request_key(stem):
    """handoff:<stem>, or handoff:<hash of stem> for one past STEM_MAX or holding a character a key may not."""
    if len(stem) <= STEM_MAX and KEY_CHARS.fullmatch(stem):
        return f"handoff:{stem}"
    return "handoff:" + hashlib.sha256(stem.encode(errors="surrogateescape")).hexdigest()[:16]


def overlap_lines(ledger, repo, brief, text):
    """(each hit line, each reason the lookup failed or left work out) of the brief's files against the ledger's open
    work, the open task whose brief this is left out, as `cos overlap --brief` reads it."""
    board = effects.read_board(dict(os.environ, LEDGER_DIR=ledger))
    if board is None:
        return [], [f"the board of {ledger} cannot be read"]
    mine = overlap.first_brief(brief)
    skip = next((t["id"] for t in board["tasks"] if t.get("state") not in overlap.ENDED
                 and (t.get("fields") or {}).get("brief") and overlap.first_brief(t["fields"]["brief"]) == mine), None)
    try:
        hits, unread = overlap.overlaps(board, repo, spec.files(text)[0], skip)
    except overlap.GitError as e:
        return [], [str(e)]
    return [overlap.line(h) for h in hits], unread


def ended(ledger, req):
    """req's status when the ledger closed it (done, dropped), None while open, "of unknown status" when the board
    cannot be read."""
    board = effects.read_board(dict(os.environ, LEDGER_DIR=ledger))
    if board is None:
        return "of unknown status (its board cannot be read)"
    return next((r["status"] for r in board.get("requests", []) if r.get("id") == req
                 and r.get("status") in overlap.ENDED), None)


def main(argv):
    p = argparse.ArgumentParser(prog="cos handoff", usage=USAGE[len("usage: "):], add_help=False)
    p.add_argument("brief", nargs="?")
    p.add_argument("--where")
    p.add_argument("--repo", default=".")
    p.add_argument("--evidence", action="append", default=[])
    a = p.parse_args(argv)
    overlap.forget_context()
    if (a.brief is None) == (a.where is None) or (a.where is not None and a.evidence):
        print(USAGE, file=sys.stderr)
        return 2
    if a.where is not None and (not a.where or a.where.startswith(".") or "/" in a.where or "\n" in a.where):
        return refuse(f"--where takes a plain file name (no /, no leading dot), not {a.where!r}")
    repo = os.path.abspath(a.repo)
    try:
        overlap.git(repo, "rev-parse", "--git-dir")
    except overlap.GitError:
        return refuse(f"not a git repo: {a.repo}")
    found = flag.repo_ledgers(repo)
    if found is None:
        return refuse(f"cannot read the main checkout of {a.repo}")
    if not found:
        print(f"no ledger for {repo} on this machine ({effects.state_root()}), so no chief takes a hand-off for it: "
              f"build the change in this session")
        return 3
    if len(found) > 1:
        return refuse(flag.several(repo, found))
    ledger = found[0]
    name, briefs = Path(ledger).name, f"{ledger}/briefs"
    if a.where is not None:
        print(f"brief: {briefs}/{a.where}.md", f"evidence: {briefs}/evidence/{a.where}/", spec.TEMPLATE, sep="\n")
        return 0

    brief = os.path.realpath(a.brief)
    stem = Path(brief).stem
    default = f"{briefs}/evidence/{stem}"
    evidence = a.evidence or ([default] if os.path.isdir(default) else [])
    home = os.path.realpath(briefs) + os.sep
    bad = [] if os.path.isfile(a.brief) else [f"no brief file at {a.brief}"]
    bad += [f"no such evidence: {e}" for e in a.evidence if not os.path.exists(e)]
    bad += [f"{os.path.realpath(path)} lies outside {briefs}/" for path in [a.brief, *evidence]
            if os.path.exists(path) and not os.path.realpath(path).startswith(home)]
    # The key and the default evidence come from the stem, so two briefs in two subfolders would share them.
    if os.path.isfile(a.brief) and os.path.dirname(brief) != os.path.realpath(briefs):
        bad.append(f"{brief} is not directly in {briefs}/")
    if not evidence:
        bad.append(f"no evidence: save the run that shows the gap in {default}/, or name each path under {briefs}/ "
                   f"with --evidence")
    if any("\n" in os.path.realpath(path) for path in [a.brief, *evidence]):
        bad.append("a path may not hold a newline")
    try:
        "".join(os.path.realpath(path) for path in [a.brief, *evidence]).encode()
    except UnicodeEncodeError:
        bad.append("a path must be UTF-8")
    if bad:
        return refuse(*bad, f"write the brief and its evidence under {briefs}/ (cos handoff --where <name> prints where)")
    try:
        with open(brief, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError as e:
        return refuse(f"cannot read {a.brief}: {e.strerror}")
    if spec.main(["spec.py", a.brief]):
        return 2

    lines, failed = overlap_lines(ledger, repo, brief, text)
    for why in failed:
        print(f"cos handoff: overlap lookup failed: {why}", file=sys.stderr)
    # A path git printed in bytes that are no UTF-8 prints as those bytes.
    sys.stdout.reconfigure(errors="surrogateescape")
    for line in lines:
        print(f"overlap: {line}")
    _, head = flag.sender()
    noted = [f"overlap: {line}" for line in lines] + [f"overlap: lookup failed: {why}" for why in failed]
    request = "\n".join([f"HANDOFF {stem} {head}: start a lead from the brief {shlex.quote(brief)}",
                         f"evidence: {' '.join(shlex.quote(os.path.realpath(e)) for e in evidence)}",
                         *(noted or ["overlap: none"])])
    key = request_key(stem)
    ok, out, err = effects.run("ledger", "request", "--as", "handoff", "--json", "--key", key, "--", request,
                               env=dict(os.environ, LEDGER_DIR=ledger))
    if not ok:
        print(f"cos handoff: ledger request in {name} failed: {err.strip()}", file=sys.stderr)
        return 1
    req = json.loads(out)
    if req.get("existing"):
        status = ended(ledger, req["task"])
        print(f"{req['task']} already filed in {name} (key {key}) and {status}; not filed or rung again: a brief for "
              f"new work needs a name of its own" if status else
              f"{req['task']} already open in {name} (key {key}); not rung again")
        return 0
    import review_queue  # here, not at the top: only a new request rings, and review_queue imports most of cos/bin
    reached, _ = review_queue.send_chief(ledger, f"HANDOFF {req['task']} in {name}: start a lead from the brief "
                                                 f"{shlex.quote(brief)}. Read it with `ledger show {req['task']}`.")
    print(f"filed {req['task']} in {name}; " + ("rang its chief" if reached else
                                                f"no live chief reached, so it waits on {name}'s board for its "
                                                f"chief's next start"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
