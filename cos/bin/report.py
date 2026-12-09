#!/usr/bin/env python3
"""cos report: how the leads of one ledger did in the last days, read from the ledger, the reviewer logs and the lead
transcripts on this machine.

  cos report [--since <days>]

For the ledger LEDGER_DIR names and the last <days> days (7 by default) it prints the tasks whose PR merged (a task
`done` with a `pr`, by the time its state was set to done); reviewer asks per merged task, an ask being a line of a
`reviewer` or `reviewer-<x>` teammate's log here whose `from` is the task (or `<task> via <machine>`) and whose outcome is not `lesson`; tokens
per merged task, from its `lead_conversation`'s transcript and its subagents', one call per message id; the lessons
recorded, and each class (the slug a lesson opens with, `lesson: [<class>] ...`) seen on two or more tasks; and each
task with `repairs`, whenever set, the PR it repairs and the task whose `pr` is that PR.
It calls no model and no network and writes nothing. A source it cannot read is named with its cause on stderr, and
the run exits 1; a usage error exits 2.

Runs under the system python3 (3.9); stdlib only.
"""
import sys

sys.dont_write_bytecode = True  # writes nothing, no module's .pyc included
import json
import os
import re
import statistics
import subprocess
import time
from pathlib import Path

import actions
import keys
import profiles
from waiting import entries

USAGE = "usage: cos report [--since <days>]"
CLASS = re.compile(r"\[([A-Za-z0-9][A-Za-z0-9-]*)\]\s")
UNITS = {"input_tokens": 1, "cache_creation_input_tokens": 1.25, "cache_read_input_tokens": 0.1, "output_tokens": 5}


class Unread(Exception):
    pass


def shown(text):
    """text on one line: as typed when every character prints, else quoted and escaped."""
    text = str(text)
    return text if text.isprintable() else json.dumps(text)


def ledger(*args):
    """ledger <args> --json, read; Unread with ledger's own error when it fails."""
    try:
        done = subprocess.run(["ledger", *args, "--json"], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                              env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    except OSError as e:
        raise Unread(f"ledger {' '.join(args)} failed: {e}") from None
    try:
        if done.returncode == 0:
            return json.loads(done.stdout)
    except ValueError:
        pass
    raise Unread(f"ledger {' '.join(args)} failed: {(done.stderr.strip() or done.stdout.strip() or 'no output')}")


def merged_at(task):
    """When the first set of state=done on task landed: a later one repeats it."""
    return min((e["at"] for e in ledger("show", task)["history"]
                if e.get("kind") == "set" and e.get("fields", {}).get("state") == "done"), default="")


def asks(tasks, errors):
    """{task: its reviewer asks} from every reviewer log under the state root, each file once; None when there is no
    log, and a label saying how many logs could not be read."""
    root, seen, unread = profiles.state_root() / "teammates", set(), 0
    try:
        names = sorted(d.name for d in root.iterdir() if d.name == "reviewer" or d.name.startswith("reviewer-"))
    except FileNotFoundError:
        names = []
    except OSError as e:
        errors.append(f"{root}: {e}")
        return None, ""
    found = dict.fromkeys(tasks, 0)
    for name in names:
        log = root / name / "requests.jsonl"
        try:
            st = log.stat()
            if (st.st_dev, st.st_ino) in seen:
                continue
            seen.add((st.st_dev, st.st_ino))
            lines, skipped = entries(log)
        except FileNotFoundError:
            continue
        except OSError as e:
            errors.append(f"{log}: {e}")
            unread += 1
            continue
        if skipped:
            errors.append(f"{log}: {skipped} lines skipped, each no JSON object")
        for e in lines:
            asker = str(e.get("from")).partition(" via ")[0]  # an ask relayed from another machine, as verify.judge reads it
            if asker in found and e.get("outcome") != "lesson":
                found[asker] += 1
    return (found if seen else None), (f" ({unread} logs unread)" if unread else "")


def tokens(fields, errors):
    """The units of the lead transcript fields name and its subagents', or None when it is not on this machine."""
    account = fields.get("account", "")
    path = actions.transcript(fields.get("lead_conversation", ""),
                              *([account] if os.path.isabs(account) and os.path.isdir(account) else []))
    if not path:
        return None
    calls = {}
    for f in actions.session_files(path):
        try:
            records = actions.numbered(f)
        except OSError as e:
            errors.append(f"{f}: {e}")
            return None
        for _, r in records:
            m = r.get("message")
            u = m.get("usage") if isinstance(m, dict) and m.get("id") else None
            if isinstance(u, dict) and (u.get("output_tokens") or 0) >= (calls.get(m["id"], {}).get("output_tokens") or 0):
                calls[m["id"]] = u  # a streamed call's records grow; its last and largest counts
    return sum(w * (u.get(k) or 0) for u in calls.values() for k, w in UNITS.items())


def ranked(label, counts, show="{:g}".format):
    """A line with the median and maximum of counts ({task: n}), then its three highest by name."""
    if not counts:
        return [f"{label}: none"]
    top = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return ([f"{label}: median {show(statistics.median(counts.values()))}, max {show(top[0][1])}"]
            + [f"  {shown(task)} {show(n)}" for task, n in top[:3]])


def report(days):
    root = os.environ.get("LEDGER_DIR") or ""
    if not root:
        raise Unread("LEDGER_DIR is not set")
    if not (Path(root) / "events.jsonl").is_file():
        raise Unread(f"no ledger at {shown(root)}: it holds no events.jsonl")
    since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - days * 86400))
    tasks = ledger("board", "--all")["tasks"]
    errors, merged = [], []
    for t in tasks:
        if t["state"] == "done" and t["fields"].get("pr") and t["updated"] >= since:
            try:
                merged.append((merged_at(t["id"]), t))
            except Unread as e:  # a task named all digits reads as an inbox item
                errors.append(str(e))
    merged = [t for at, t in sorted(merged, key=lambda m: (m[0], m[1]["id"])) if at >= since]
    out = [f"cos report: ledger {shown(Path(root).name)}, the last {days} days", f"merged: {len(merged)} tasks"]
    out += [f"  {shown(t['id'])} {shown(t['fields']['pr'])} {shown(t['title'])}" for t in merged]
    counts, partial = asks([t["id"] for t in merged], errors)
    out += ranked("reviewer asks per merged task" + partial, counts) if counts is not None else \
        [f"reviewer asks per merged task: no reviewer log under {profiles.state_root() / 'teammates'}"]
    units = {t["id"]: tokens(t["fields"], errors) for t in merged}
    gone = sorted(task for task, n in units.items() if n is None)
    out += ranked("tokens per merged task (input x1, cache write x1.25, cache read x0.1, output x5)",
                  {task: n for task, n in units.items() if n is not None}, lambda n: f"{n / 1e6:.1f}M")
    out += [f"  not in reach: {', '.join(map(shown, gone))}"] if gone else []
    notes = [n for n in ledger("recall", "--tag", "lesson")["notes"] if n["at"] >= since]
    classes = {}
    for n in notes:
        m = CLASS.match(n["text"])
        if m:
            classes.setdefault(m.group(1), []).append(n)
    out.append(f"lessons: {len(notes)} recorded, {sum(not CLASS.match(n['text']) for n in notes)} with no class")
    for name, found in sorted(classes.items()):
        on = sorted({n["task"] for n in found})
        if len(on) >= 2:
            out.append(f"  [{name}] on {len(on)} tasks: {', '.join(map(shown, on))}")
            out += [f"    {shown(n['task'])}: {shown(n['text'])}" for n in found]
    fixes = [t for t in tasks if t["fields"].get("repairs")]
    out.append(f"repairs: {len(fixes)} tasks")
    for t in sorted(fixes, key=lambda t: t["id"]):
        key = keys.change_key(t["fields"]["repairs"])
        built = sorted(o["id"] for o in tasks if key and o["id"] != t["id"] and o["fields"].get("pr")
                       and keys.change_key(o["fields"]["pr"]) == key)
        out.append(f"  {shown(t['id'])} repairs {shown(t['fields']['repairs'])}, "
                   + ("no PR URL" if not key else "built by " + (", ".join(map(shown, built)) or "no task on this ledger")))
    return out, errors


def main(argv):
    days = 7
    if argv[:1] == ["--since"] and len(argv) == 2 and re.fullmatch(r"[1-9][0-9]{0,4}", argv[1]):
        days = int(argv[1])
    elif argv:
        print(USAGE, file=sys.stderr)
        return 2
    try:
        out, errors = report(days)
    except Unread as e:
        print(f"cos report: {e}", file=sys.stderr)
        return 1
    print("\n".join(out))
    for e in errors:
        print(f"cos report: {shown(e)}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
