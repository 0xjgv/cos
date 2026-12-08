#!/usr/bin/env python3
"""cos flag <ledger|repo> "<issue>" [--evidence <path>]... [--key <key>]: any agent on this machine files a defect it
found in another repo's code, cos's own included, as an open inbox item for that repo's chief, and rings that chief at
its live Reason address.

The target, first hit wins: a repo directory, for the ledger whose chief.json cwd shares its main checkout, else none; a ledger
under the state root by name; cos-<target>; owner/repo or a GitHub URL, for the ledger whose chief's origin it is.
Several ledgers for one repo, or none, is refused (exit 2): a ledger lives on its chief's machine. So is an empty
issue, or an evidence path that does not exist or, made absolute, holds a newline, which would end the evidence line.

The item (ledger ask - --to driver --as flag --ring) names the sender: its ledger, LEDGER_AS, conversation, repo,
branch and commit (sender), then each evidence path, made absolute. Its key is --key, else
flag:<hash of the ledger and the issue>, so the same issue flagged again, by anyone, finds the open item: that is not
rung again. A new item rings the ledger's live chief (review_queue.ring_held, under the ledger's deliver.lock, held
from before the ledger ask (hold); with a lock it cannot open it files the item and does not ring, and says so, unless
the lock's folder was not made yet, when it rings once the ledger ask made it); with none reached, or not rung, its
ring stays pending, and cos watchdog --auto rings the chief with it until one is reached, once, for a ledger it reads
(effects.watched); another waits in its inbox for its chief's next start.
Exits 0 once the item is written or found, 1 when the ledger refuses it.

Runs under the system python3 (3.9); stdlib only."""
import argparse
import contextlib
import hashlib
import json
import os
import shlex
import stat
import sys
from pathlib import Path

import claim
import effects
import identities

USAGE = 'usage: cos flag <ledger|repo> "<issue>" [--evidence <path>]... [--key <key>]'


def chief_cwd(ledger):
    try:
        cwd = json.loads((Path(ledger) / "chief.json").read_text()).get("cwd")
    except (OSError, ValueError, AttributeError):
        return None
    return cwd if isinstance(cwd, str) and os.path.isdir(cwd) else None


def repo_ledgers(directory, registered=False):
    """Each ledger whose chief.json cwd shares directory's main checkout; with registered, also a folder of the state
    root holding chief.json but no events.jsonl yet, since `cos chief` registers its chief before the ledger's first
    write (`cos handoff`, which must not tell a thread to build where a chief works); there, when none matches, an OSError
    naming the first entry whose chief.json it could not stat, since that entry may be the repo's. None when directory is no folder git
    reads."""
    main = effects.main_checkout(directory) if os.path.isdir(directory) else None
    if not main:
        return None
    root = effects.state_root()
    if not registered:
        dirs = effects.ledgers()[1]
        return [d for d in dirs if (cwd := chief_cwd(d)) and effects.main_checkout(cwd) == main]
    try:
        names = sorted(n for n in os.listdir(root) if not n.startswith("."))
    except FileNotFoundError:
        names = []
    # Each name on its own, so one entry the scan cannot read hides no other.
    found, unread = [], []
    for n in names:
        try:
            regular = stat.S_ISREG(os.stat(f"{root}/{n}/chief.json").st_mode)
        except (FileNotFoundError, NotADirectoryError):
            continue
        except OSError as e:
            unread.append(e)
            continue
        if regular and (cwd := chief_cwd(f"{root}/{n}")) and effects.main_checkout(cwd) == main:
            found.append(f"{root}/{n}")
    if not found and unread:
        raise unread[0]
    return found


def several(target, found):
    """The refusal of target, the repo of each ledger of found, two or more."""
    return f"{target} is the repo of {len(found)} ledgers, {', '.join(Path(d).name for d in found)}: name one"


def resolve(target):
    """(the ledger directory target names, None), or (None, why not)."""
    root, dirs = effects.ledgers()
    names = {Path(d).name: d for d in dirs}
    # A repo on disk is the most explicit target: it names its own ledger or none, never one it shares a name with.
    found = repo_ledgers(target)
    if found is None:
        for name in (target, f"cos-{target}"):
            if name in names:
                return names[name], None
        m = claim.GITHUB.search(target)
        repo = (f"{m[1]}/{m[2]}" if m else target).lower()
        found = [d for d in dirs if (cwd := chief_cwd(d)) and claim.github_repo(cwd, "origin") == repo] \
            if claim.REPO.fullmatch(repo) else []
    if len(found) == 1:
        return found[0], None
    if found:
        return None, several(target, found)
    return None, (f"no ledger for {target} on this machine ({root}); a ledger lives on its chief's machine, so run cos "
                  f"flag there or message its chief over Reason. Ledgers here: {', '.join(names) or 'none'}")


def sender():
    """(who: <ledger>/<task>, the words that name the sender: from <who> (<conversation>) in <repo> @ <branch> <sha7>),
    which start a flag's item after FLAG and a hand-off's request after HANDOFF."""
    ledger, here = os.environ.get("LEDGER_DIR"), os.getcwd()
    who = f"{Path(ledger).name if ledger else '-'}/{os.environ.get('LEDGER_AS') or '-'}"
    top = claim.git(here, "rev-parse", "--show-toplevel") or here
    branch = claim.git(here, "branch", "--show-current") or "-"
    sha = claim.git(here, "rev-parse", "--short=7", "HEAD") or "-"
    return who, f"from {who} ({identities.current() or '-'}) in {top} @ {branch} {sha}"


def normal(issue):
    """An issue's words as its key compares them, whatever their case and spacing."""
    return " ".join(issue.lower().split())


def hold(held, ledger):
    """Takes the ledger's deliver.lock into held, an ExitStack, for a cos tell or cos flag about to file an item and
    ring with it: None once held, else why not, and the item is filed unrung. A path that is not absolute, which its
    ledger ask refuses, gets no lock, so no lock file lands in the caller's folder. Any lock that cannot be opened (a
    ledger folder not made yet, which its ledger ask makes, one it cannot read, a directory at deliver.lock) is the
    error, which ring reports."""
    if not os.path.isabs(ledger):
        return "the ledger refuses its path"
    try:
        held.enter_context(effects.deliver_lock(ledger))
    except OSError as exc:
        return exc
    return None


def ring(ledger, n, text, unheld=None):
    """The line to print for new item #n, filed with --ring, once text is given to the ledger's live chief
    (review_queue.ring_held): whether it was reached, and what happens when it was not: cos watchdog --auto rings it
    again for a ledger it reads (effects.watched), else it waits in the inbox for its chief's next start. The caller
    holds the ledger's deliver.lock (effects.deliver_lock) from before its ledger ask, so this first ring comes before
    any watchdog's; a caller that could not open it passes the error (unheld), and the item is not rung, since a send
    needs the lock, unless the lock's folder was missing (FileNotFoundError): the ledger ask made it, so the lock is
    tried once more, never waited for (review_queue.ring_item). `cos tell` rings with it too."""
    import review_queue  # here, not at the top: only a new item rings, and review_queue imports most of cos/bin
    name, got = Path(ledger).name, None
    if isinstance(unheld, FileNotFoundError):
        try:
            got = review_queue.ring_item(ledger, n, text, wait=False)
            unheld = "another run holds it" if got[0] == "busy" else None
        except OSError as exc:
            unheld = exc
    elif unheld is None:
        got = review_queue.ring_held(ledger, n, text)
    waits = "; it waits in the inbox for its chief's next start"
    if unheld is not None:
        return f"filed #{n} in {name}; not rung: its deliver.lock: {unheld}" + (
            ", so cos watchdog --auto rings its chief once it can take the lock" if effects.watched(ledger) else waits)
    state, how = got
    if state in ("waiting", "absent", "failed"):
        how += ", so cos watchdog --auto rings its chief again until one is reached" if effects.watched(ledger) else waits
    return f"filed #{n} in {name}; {how}"


def main(argv):
    p = argparse.ArgumentParser(prog="cos flag", usage=USAGE[len("usage: "):], add_help=False)
    p.add_argument("target")
    p.add_argument("issue")
    p.add_argument("--evidence", action="append", default=[])
    p.add_argument("--key")
    a = p.parse_args(argv)
    issue = a.issue.strip()
    missing = [e for e in a.evidence if not os.path.exists(e)]
    paths = [os.path.abspath(e) for e in a.evidence]
    refused = ("no issue given" if not issue else f"no such evidence: {', '.join(missing)}" if missing
               else "an evidence path may not hold a newline" if any("\n" in e for e in paths) else None)
    if refused:
        print(f"cos flag: {refused}", file=sys.stderr)
        return 2
    ledger, why = resolve(a.target)
    if why:
        print(f"cos flag: {why}", file=sys.stderr)
        return 2
    name = Path(ledger).name
    who, head = sender()
    text = f"FLAG {head}: {issue}" + (f"\nevidence: {' '.join(shlex.quote(p) for p in paths)}" if paths else "")
    key = a.key or "flag:" + hashlib.sha256("\n".join([name, normal(issue)]).encode()).hexdigest()[:16]
    with contextlib.ExitStack() as held:
        unheld = hold(held, ledger)
        ok, out, err = effects.run("ledger", "ask", "-", text, "--to", "driver", "--as", "flag", "--json", "--key",
                                   key, "--ring", env=dict(os.environ, LEDGER_DIR=ledger))
        if not ok:
            print(f"cos flag: ledger ask in {name} failed: {err.strip()}", file=sys.stderr)
            return 1
        item = json.loads(out)
        if item.get("existing"):
            print(f"#{item['seq']} already open in {name} (key {key}); not rung again")
            return 0
        n, line = item["seq"], issue.splitlines()[0]
        line = line if len(line) <= 200 else line[:197] + "..."
        print(ring(ledger, n, f"FLAG #{n} in {name} from {who}: {line}. Read it with `ledger show #{n}`; triage, "
                              f"then `ledger answer {n} \"<what you did>\"`.", unheld))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
