"""The grammar of a ledger request's `when`: space-separated terms, all of which must hold for the request to fire.

  <task>, <ledger>/<task>   that task is done or dropped (a ledger here, by its directory name: cos-app.codex too)
  <PR url>                  https://github.com/<owner>/<repo>/pull/<n> is merged or closed; kept as its change key
                            (keys.change_key), which drops a trailing /, sub-path (/files), ?query or #fragment
                            pasted with it; a backslash, a . or .. segment and PR 0 refused
  <UTC time>                2026-12-03T15:00Z or 2026-12-03T15:00:30Z has passed
  queue<N                   fewer than N PRs wait on the human in cos queue
  leads<N                   fewer than N open tasks with a lead in this ledger
  load<N                    this machine's 1-minute load average is below N

`ledger` (cos/ledger/cli.py, which loads this file by its path) refuses a bad term at filing; `cos promises`
(promises.py) judges each. Loads keys.py by its path, as the ledger loads this file, and imports no other sibling.
Runs under the system python3 (3.9); stdlib only."""
import importlib.util
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import List, NamedTuple

_spec = importlib.util.spec_from_file_location("keys", Path(__file__).resolve().with_name("keys.py"))
keys = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(keys)

NAME = r"[a-z0-9][a-z0-9_-]{0,62}"
# A ledger is a directory, whose name holds up to 255 bytes: cos chief's <cos-<repo dir>>.<harness> outruns 64.
TASK = re.compile(rf"(?:([A-Za-z0-9][A-Za-z0-9._-]{{0,254}})/)?({NAME})")
REQUEST = re.compile(r"req-[0-9]+")
TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}(:[0-9]{2})?Z")
CAP = re.compile(r"(queue|leads|load)<([0-9]+(?:\.[0-9]+)?)")


class Term(NamedTuple):
    kind: str  # task, pr, time, queue, leads or load
    text: str  # as the ledger keeps it: as written, a PR URL as its change key
    value: object  # task: (ledger or None, task); pr: its key; time: epoch seconds; queue, leads: int; load: float


def term(text):
    if m := TASK.fullmatch(text):
        if REQUEST.fullmatch(m[2]):
            raise ValueError(f"{text}: {m[2]} is a request; a term names a task")
        return Term("task", text, (m[1], m[2]))
    if keys.is_pr(text):
        key = keys.change_key(text)
        return Term("pr", key, key)
    if m := keys.PR.fullmatch(text.replace("\\", "/")):
        # A browser reads a backslash as a / (so /pull/12\files is a PR URL to it), and resolves a . or .. segment
        # (%2e too), so /pull/12/../13 is #13 and /o/../pull/12 no PR: refuse it anywhere rather than guess.
        raise ValueError(f"{text}: " + ("a PR URL holds no backslash" if "\\" in text else
                                        "no PR is numbered 0" if not int(m[3]) else "a PR URL holds no . or .. segment"))
    if TIME.fullmatch(text):
        try:
            at = datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ" if text.count(":") == 2 else "%Y-%m-%dT%H:%MZ")
        except ValueError as exc:
            raise ValueError(f"{text}: not a time: {exc}") from None
        return Term("time", text, at.replace(tzinfo=timezone.utc).timestamp())
    if m := CAP.fullmatch(text):
        kind, n = m[1], m[2]
        if kind == "load" and float(n) > 0:
            return Term(kind, text, float(n))
        if kind != "load" and "." not in n and int(n) >= 1:
            return Term(kind, text, int(n))
        raise ValueError(f"{text}: {kind}<N takes "
                         + ("a number above 0" if kind == "load" else "a whole number from 1"))
    raise ValueError(f"{text}: not a term: a task, <ledger>/<task>, a PR URL, a UTC time (2026-12-03T15:00Z), "
                     f"queue<N, leads<N or load<N")


def beside(ledger, name):
    """The ledger directory a <name>/<task> term in ledger names: name beside ledger's path as given, not where a
    symlink leads, as cos promises reads it under the state root."""
    return os.path.join(os.path.dirname(os.path.abspath(ledger)), name)


def own(ledger, name):
    """Whether a <name>/<task> term names ledger, a ledger's directory, itself: by its name, or by another a
    case-insensitive volume or a symlink beside it finds it by (cos-App's cos-app/build)."""
    other = beside(ledger, name)
    return os.path.isdir(other) and os.path.samefile(other, ledger)


def parse(text) -> List[Term]:
    """text's terms, or ValueError naming the first bad one."""
    terms = [term(t) for t in text.split()]
    if not terms:
        raise ValueError("when holds no term")
    return terms
