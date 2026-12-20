#!/usr/bin/env python3
"""cos handoff <brief> [--repo <dir>] [--evidence <path>]...: a session outside any lead (a thread) hands a brief it
wrote to its repo's chief, as one request on the repo's ledger, and rings that chief at its live Reason address.
cos handoff --where <name> [--repo <dir>] prints where to write that brief and its evidence first.

The ledger: the one whose chief.json cwd shares --repo's main checkout (default: the current directory), as `cos flag`
resolves a directory, whatever LEDGER_DIR says, events.jsonl or not (cos chief registers before the first write).
--where prints `brief: <ledger>/briefs/<name>.md`, `evidence: <ledger>/briefs/evidence/<name>/` and spec.py's template,
and writes nothing; <name> is a plain file name. It refuses (exit 2) a name whose brief exists, so no thread writes
over another's, and an evidence folder that, made real, lies outside <ledger>/briefs/ (a link to a scratchpad).

Refused before any write (exit 2): --repo that is no git repo, or whose main checkout git cannot read; a repo several
ledgers share; a brief or evidence path that is missing, holds a newline or no UTF-8 or, made real, lies outside
<ledger>/briefs/; a brief not directly in <ledger>/briefs/ or not named *.md, since its stem keys the request; no
evidence folder, where the chief and the thread write answers, among the --evidence paths (default:
<ledger>/briefs/evidence/<brief stem>/ when it exists); a brief out of spec.py's shape, with spec.py's own lines and
template. A repo with no ledger here exits 3 with one line on stdout, so the thread builds the change itself.
Then it runs cos overlap's lookup (overlap.overlaps()) on the brief's `files:` line, every open task included, and
prints each line as `overlap: <line>`. A hit never refuses: the chief answers it at cos start.
A lookup that fails, or leaves work out, warns on stderr and goes into the request as `overlap: lookup failed: <why>`.

The request (ledger request --as handoff, its text on stdin), each path made real, absolute and shell-quoted, a git
path in bytes that are no UTF-8 as a backslash escape, the sender named as cos flag names one:
  HANDOFF <stem> from <who> (<conversation>) in <repo> @ <branch> <sha7>: start a lead from the brief <path>
  evidence: <path> ...
  overlap: <line>, one per hit, else overlap: none
Its key is handoff:<brief stem>, or handoff#<hash of the stem> for a stem past 112 characters or holding one a ledger
key may not, so a second run finds that request, open or closed. Its ring is an item on it, handoff-ring:<request>,
which flag.ring gives the ledger's live chief; while none is reached a second run or cos watchdog --auto rings again.
It cannot tell whether the human asked for the hand-off: the handoff skill carries that rule.
Exits 0 once the request is filed or found, 1 when the ledger refuses a write or the board cannot be read, 2 when refused, 3 with no ledger for the repo
on this machine.

Runs under the system python3 (3.9); stdlib only."""
import argparse
import hashlib
import json
import os
import re
import shlex
import subprocess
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
    """handoff:<stem>, or handoff#<hash of stem> for one past STEM_MAX or holding a character a key may not: another
    prefix, so no stem's literal key is another's hash."""
    if len(stem) <= STEM_MAX and KEY_CHARS.fullmatch(stem):
        return f"handoff:{stem}"
    return "handoff#" + hashlib.sha256(stem.encode(errors="surrogateescape")).hexdigest()[:16]


def overlap_lines(ledger, repo, text):
    """(each hit line, each reason the lookup failed or left work out) of the brief's files against the ledger's open
    work, as `cos overlap <path>...` reads it: a thread is no task, so no task is left out."""
    board = effects.read_board(dict(os.environ, LEDGER_DIR=ledger))
    if board is None:
        return [], [f"the board of {ledger} cannot be read"]
    try:
        hits, unread = overlap.overlaps(board, repo, spec.files(text)[0])
    except overlap.GitError as e:
        return [], [str(e)]
    return [overlap.line(h) for h in hits], unread


def view(ledger, req):
    """req's row on the ledger's board, {status, children, ...}; None when the board cannot be read."""
    board = effects.read_board(dict(os.environ, LEDGER_DIR=ledger)) or {}
    return next((r for r in board.get("requests", []) if r.get("id") == req), None)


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
    try:
        found = flag.repo_ledgers(repo, registered=True)
    except OSError as e:
        return refuse(f"cannot read the state root, so whether a chief works in {repo} is unknown: {e}")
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
    home = os.path.realpath(briefs) + os.sep
    if a.where is not None:
        taken, folder = f"{briefs}/{a.where}.md", f"{briefs}/evidence/{a.where}"
        if os.path.lexists(taken):
            return refuse(f"{taken} exists: pick another name, or send it with `cos handoff {shlex.quote(taken)}`")
        if not os.path.realpath(folder).startswith(home):
            return refuse(f"{os.path.realpath(folder)} lies outside {briefs}/: make {folder}/ a folder, not a link")
        for where in (briefs, f"{briefs}/evidence", folder):
            if os.path.lexists(where) and not os.path.isdir(where):
                return refuse(f"{where} exists and is no folder: move it" + (", or pick another name" if where == folder else ""))
        print(f"brief: {taken}", f"evidence: {folder}/", spec.TEMPLATE, sep="\n")
        return 0

    brief = os.path.realpath(a.brief)
    stem = Path(brief).stem
    default = f"{briefs}/evidence/{stem}"
    evidence = [os.path.realpath(e) for e in a.evidence or ([default] if os.path.isdir(default) else [])]
    bad = [] if os.path.isfile(brief) else [f"no brief file at {a.brief}"]
    bad += [f"no such evidence: {e}" for e in a.evidence if not os.path.exists(e)]
    bad += [f"{path} lies outside {briefs}/" for path in [brief, *evidence]
            if os.path.exists(path) and not path.startswith(home)]
    # The key and the default evidence come from the stem, so two briefs in two subfolders, or api.md and api.txt,
    # would share them.
    if os.path.isfile(brief) and os.path.dirname(brief) + os.sep != home:
        bad.append(f"{brief} is not directly in {briefs}/")
    if Path(brief).suffix != ".md":
        bad.append(f"{brief} is not a .md file")
    if not any(os.path.isdir(e) for e in evidence):
        bad.append(f"no evidence folder: save the run that shows the gap, and later answers, in {default}/, or name a "
                   f"folder under {briefs}/ with --evidence")
    if any("\n" in path for path in [brief, *evidence]):
        bad.append("a path may not hold a newline")
    try:
        "".join([brief, *evidence]).encode()
    except UnicodeEncodeError:
        bad.append("a path must be UTF-8")
    if bad:
        return refuse(*bad, f"write the brief and its evidence under {briefs}/ (cos handoff --where <name> prints where)")
    try:
        with open(brief, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError as e:
        return refuse(f"cannot read {a.brief}: {e.strerror}")
    problems = spec.problems(text)
    if problems:
        print(*[f"{a.brief}: {problem}" for problem in problems], spec.TEMPLATE, sep="\n", file=sys.stderr)
        return 2

    lines, failed = overlap_lines(ledger, repo, text)
    for why in failed:
        print(f"cos handoff: overlap lookup failed: {why}", file=sys.stderr)
    # A path git printed in bytes that are no UTF-8 prints as those bytes.
    sys.stdout.reconfigure(errors="surrogateescape")
    for line in lines:
        print(f"overlap: {line}")
    _, head = flag.sender()
    noted = [f"overlap: {line}" for line in lines] + [f"overlap: lookup failed: {why}" for why in failed]
    request = "\n".join([f"HANDOFF {stem} {head}: start a lead from the brief {shlex.quote(brief)}",
                         f"evidence: {' '.join(shlex.quote(e) for e in evidence)}",
                         *(noted or ["overlap: none"])])
    key = request_key(stem)
    try:
        # On stdin: the overlap lines can pass the argv limit (Linux's 128 KiB per argument). A path git printed in
        # bytes that are no UTF-8 goes in as a \udcXX escape.
        done = subprocess.run(["ledger", "request", "--as", "handoff", "--json", "--key", key, "--", "-"],
                              input=request, capture_output=True, encoding="utf-8", errors="backslashreplace",
                              env=dict(os.environ, LEDGER_DIR=ledger, PYTHONIOENCODING="utf-8"))
        refused = done.stderr if done.returncode else None
    except OSError as e:
        refused = str(e)
    if refused is not None:
        print(f"cos handoff: ledger request in {name} failed: {refused.strip()}", file=sys.stderr)
        return 1
    req = json.loads(done.stdout)
    if req.get("existing"):
        row = view(ledger, req["task"])
        if row is None:
            print(f"cos handoff: {req['task']} already filed in {name} (key {key}), but the board cannot be read, so "
                  f"whether its chief was rung is unknown; run this again", file=sys.stderr)
            return 1
        if row["status"] in overlap.ENDED:
            print(f"{req['task']} already filed in {name} (key {key}) and {row['status']}; not filed or rung again: a "
                  f"brief for new work needs a name of its own")
            return 0
        if row["children"]:  # its first item is the ring below; one with none, which an older cos filed, has a lead
            bell = next((c[1:] for c in row["children"] if c[0] == "#"), None)
            print(f"{req['task']} already open in {name} (key {key}); "
                  + (flag.ring(ledger, bell) if bell else "its chief has it, so not rung again"))
            return 0
    # The ring is an item on the request, so one cut or missed goes again: from a rerun, or from cos watchdog --auto.
    ok, out, err = effects.run("ledger", "ask", req["task"], f"HANDOFF {req['task']} in {name}: start a lead from the "
                               f"brief {shlex.quote(brief)}. Read it with `ledger show {req['task']}`.", "--to", "driver",
                               "--as", "handoff", "--json", "--key", f"handoff-ring:{req['task']}", "--ring",
                               env=dict(os.environ, LEDGER_DIR=ledger))
    if not ok:
        print(f"cos handoff: filed {req['task']} in {name}, but ledger ask failed, so its chief is not rung: "
              f"{err.strip()}; run this again", file=sys.stderr)
        return 1
    print(f"{req['task']} already open in {name} (key {key}); " if req.get("existing") else
          f"filed {req['task']} in {name}; ", flag.ring(ledger, json.loads(out)["seq"]), sep="")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
