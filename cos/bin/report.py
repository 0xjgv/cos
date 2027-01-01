#!/usr/bin/env python3
"""cos report: how the leads of one ledger did in the last days, read from the ledger, the reviewer logs and the lead
transcripts on this machine.

  cos report [--since <days> | --all]

--all counts tagged evidence across the local ledgers, then gives each ledger's last 30 days, unnamed: merged tasks,
outcome coverage, lessons and the classes on two or more merged tasks. It prints no task name, repo name or note text.
A malformed intervention, an unknown merge time or a failed clone read costs a count there, and the run exits 0.

For the ledger LEDGER_DIR names and the last <days> days (7 by default) it prints the tasks whose PR merged (a task
`done` with a `pr`, by the time its state was set to done); reviewer asks per merged task, an ask being a line of a
`reviewer` or `reviewer-<x>` teammate's log here whose `from` is the task (or `<task> via <machine>`) and whose outcome is not `lesson`; tokens
per merged task, from its `lead_conversation`'s transcript and its subagents', one call per message id; the lessons
recorded, and each class (the slug a lesson opens with, `lesson: [<class>] ...`) seen on two or more tasks; the
findings a lead left open (`open_risk: [<origin>] ...`) and the chief sent back (`send-back: [<origin>] ...`), counted
per origin of ORIGINS, a missing or unknown origin counted apart; and each task with `repairs`, in the whole ledger
whatever the window, the PR it repairs, the task whose `pr` is that PR and that task's `open_risk` notes.
Then, per owner/repo and in the whole ledger, each task `done` with a PR: escaped when an `outcome: [<class>] <key>`
note on it has a class but `clean` and is keyed by a commit or task, or another task's `repairs` names its PR.
A classed note keyed by a PR URL only marks the named PR, making a row with no task if needed.
A PR is to judge while a commit on the default branch of its clone reverts its own
commit (the oldest whose subject ends `(#N)` or starts `Merge pull request #N `) or, later, names #N (not owner/repo#N,
nor in a merge of a branch, nor in the own commit of a task that repairs it), and no outcome note on it is keyed by
that commit's full sha; else none found, or not on main. The clone is a task's `repo` whose origin is that owner/repo,
read with no fetch; one unknown, gone or another repo's is not scanned, its reason in the header.
When launch provenance exists it prints the recorded settings through first merge. An `intervention` task field
`<class>:<baseline-build>:<candidate-build>` compares the builds' merged tasks in the window, per repo.
Improvement opportunities list a class with lessons or confirmed escapes on two or more merged tasks of a repo in
the window, with the affected tasks' effort, outcome coverage of the repo and results by build for any intervention.
It calls no model and no network and writes nothing. A source it cannot read is named with its cause on stderr, and
the run exits 1; a usage error exits 2.

Runs under the system python3 (3.9); stdlib only.
"""
import sys

sys.dont_write_bytecode = True  # writes nothing, no module's .pyc included
import importlib.util
import json
import os
import re
import statistics
import subprocess
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import NamedTuple

import actions
import claim
import effects
import keys
import profiles
from waiting import entries

USAGE = "usage: cos report [--since <days> | --all]"
CLASS = re.compile(r"\[([A-Za-z0-9][A-Za-z0-9-]*)\](?:\s|$)")
OWN = re.compile(r"\(#([0-9]+)\)$|^Merge pull request #([0-9]+) ")  # a subject that names its own PR
REVERT = re.compile(r"This reverts commit ([0-9a-f]{40,64})\b")
MENTION = re.compile(r"([\w.-]+/[\w.-]+)?#([0-9]+)", re.ASCII)  # #N, or owner/repo#N when its group 1 is set
ORIGINS = ("brief-gap", "design", "fix-induced", "inherited", "constructed", "reviewer-wrong")
DEFAULTS = ("refs/remotes/origin/HEAD", "refs/remotes/origin/main", "refs/remotes/origin/master", "refs/heads/main",
            "refs/heads/master")
UNITS = {"input_tokens": 1, "cache_creation_input_tokens": 1.25, "cache_read_input_tokens": 0.1, "output_tokens": 5}
BUILD = re.compile(r"[0-9a-f]{7,64}")
SWEEP_DAYS, TOP_CLASSES, TOP_NOTES, NOTE_CHARS = 30, 3, 5, 500
LAUNCH_FIELDS = ("cos_build", "terms_digest", "model", "effort", "harness")


class Merge(NamedTuple):
    at: str
    launches: tuple[tuple[str, ...], ...]
    untracked: bool
    human_asks: int

    def build(self):
        """The build recorded for all tracked work, or the reason this merge can't enter a comparison."""
        if self.untracked or not self.launches:
            return "untracked"
        if len(self.launches) > 1:
            return "mixed"
        build = self.launches[0][0]
        return build if BUILD.fullmatch(build) else "unknown build"


class Outcome(NamedTuple):
    escaped: bool
    classes: set[str]
    incomplete: bool


class Measured(NamedTuple):
    """One ledger's work in a window of days: what cos report and its sweep both count."""
    since: str
    tasks: list
    merges: dict  # {task: its Merge}, oldest first
    unknown: list  # done tasks whose merge time the history cannot give
    recalled: dict  # ledger recall's notes and their tasks
    lessons: dict  # {class: the merged tasks with a lesson of it, whatever its date}
    unclassified: list  # whether each lesson in the window lacks a class
    sections: list  # the outcomes lines
    results: dict  # {task: its Outcome}
    declared: list
    malformed: list
    history: dict  # {task: its events}
    log: tuple  # the identity of the events.jsonl history came from


class Unread(RuntimeError):
    pass


class GitError(Exception):
    """A git read that failed or timed out."""


def shown(text):
    """text on one line: as typed when every character prints, else quoted and escaped."""
    text = str(text)
    return text if text.isprintable() else json.dumps(text)


def ledger(directory, *args):
    """ledger <args> --json on the ledger at directory, read; Unread with ledger's own error when it fails."""
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", LEDGER_DIR=directory)
    ok, output, error = effects.run("ledger", *args, "--json", env=env)
    try:
        if ok:
            return json.loads(output)
    except ValueError:
        pass
    raise Unread(f"ledger {' '.join(args)} failed: {error.strip() or output.strip() or 'no output'}")


def identity(file):
    stat = os.stat(file)
    return stat.st_dev, stat.st_ino


def histories(directory):
    """({task: its events}, the identity of the file they came from) for the ledger at directory, from one read by the
    ledger's own reader."""
    path = Path(__file__).resolve().parents[1] / "ledger/store.py"  # by path, as cos/ledger loads keys.py
    spec = importlib.util.spec_from_file_location("ledger_store", path)
    store = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(store)
    found, log = defaultdict(list), store.Store(directory)
    try:
        with open(log.log, "rb") as fh:
            log.log = Path(f"/dev/fd/{fh.fileno()}")  # the file whose identity is returned, whatever its path names next
            for e in log.read()[0]:
                found[e.get("task")].append(e)
            return found, identity(fh.fileno())
    except store.Corrupt as e:
        raise Unread(f"{directory}/events.jsonl: {e}") from None


def merge(task, history, url, since):
    """The first move into done for url's PR in the task's history, with lead settings and human asks through that
    move. Unread when no such move is in it. None when the last move into done and PR change both predate the window
    and there is no such move."""
    state, pr, key = "todo", None, keys.change_key(url)
    done_at = pr_at = pending = ""
    current, launches, untracked, human_asks = {}, set(), False, 0
    for e in history:
        fields = e.get("fields", {}) if e.get("kind") == "set" else {}
        current.update((k, fields[k]) for k in LAUNCH_FIELDS[2:] if k in fields)
        if "cos_build" in fields or "terms_digest" in fields:
            launch = {**current, **fields}
            launches.add(tuple(launch.get(k) or "unknown" for k in LAUNCH_FIELDS))
        pending = fields.get("launch_pending", pending)
        # Older launches may have a remembered worker but still be todo. On a fresh tracked launch, the worker can
        # write its identity or state before the start command returns and finalizes the pending launch.
        if not launches and not pending and (fields.get("lead_conversation") or fields.get("state") in (
                "active", "review", "blocked", "done")):
            untracked = True
        if e.get("kind") == "ask" and e.get("to") == "human":
            human_asks += 1
        new = (keys.change_key(fields["pr"]) if fields["pr"] else None) if "pr" in fields else pr  # pr= clears it
        pr, pr_at = new, (e["at"] if new != pr else pr_at)
        if fields.get("state") and fields["state"] != state:
            state = fields["state"]
            done_at = e["at"] if state == "done" else done_at
            if state == "done" and pr == key:
                return Merge(e["at"], tuple(sorted(launches)), untracked or bool(pending), human_asks)
    if done_at < since and pr_at < since:
        return None
    raise Unread(f"ledger show {task} holds no move into done while its pr was {url}, so its merge time is unknown")


def asks(tasks, errors):
    """({task: its reviewer asks} from every reviewer log under the state root, each file once, None when no log was
    read; a label for the line: how many logs could not be read, or that there is none)."""
    root, seen, unread, read = profiles.state_root() / "teammates", set(), 0, 0
    try:
        names = sorted(d.name for d in root.iterdir() if d.name == "reviewer" or d.name.startswith("reviewer-"))
    except FileNotFoundError:
        names = []
    except OSError as e:
        errors.append(f"{root}: {e}")
        return None, ": not counted, its folder unread"
    found = dict.fromkeys(tasks, 0)
    for name in names:
        log = root / name / "requests.jsonl"
        try:
            if (root / name).is_file():
                continue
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
        read += 1
        if skipped:
            errors.append(f"{log}: {skipped} lines skipped, each no JSON object")
        for e in lines:
            asker = str(e.get("from")).partition(" via ")[0]  # an ask relayed from another machine, as verify.judge reads it
            if asker in found and e.get("outcome") != "lesson":
                found[asker] += 1
    if not read:
        return None, f": not counted, {unread} logs unread" if unread else f": no reviewer log under {shown(root)}"
    return found, (f" ({unread} logs unread)" if unread else "")


def tokens(fields, errors):
    """The units of the lead transcript fields name and its subagents', or None when it is not on this machine."""
    account = fields.get("account", "")
    path = actions.transcript(fields.get("lead_conversation", ""),
                              *([account] if account != "default" and os.path.isdir(account) else []))
    if not path:
        return None
    calls, subagents = {}, os.path.join(os.path.splitext(path)[0], "subagents")
    try:
        os.listdir(subagents)  # session_files' glob reads an unlistable folder, or one under an unreadable parent, as empty
    except (FileNotFoundError, NotADirectoryError):  # no subagents
        pass
    except OSError as e:
        errors.append(f"{subagents}: {e}")
        return None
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


def git(where, *args, missing=False):
    """git's output in where; None when missing and git exits 1 (no such ref); GitError for any other failure or a
    timeout. It writes and fetches nothing."""
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1")
    what = f"git {' '.join(args)} in {where}"
    try:
        done = subprocess.run(("git", "-C", where, *args), stdin=subprocess.DEVNULL, capture_output=True, env=env,
                              timeout=effects.GIT_S)
    except subprocess.TimeoutExpired:
        raise GitError(f"{what} timed out after {effects.GIT_S} s") from None
    except OSError as e:
        raise GitError(f"{what}: {e}") from None
    if missing and done.returncode == 1:
        return None
    if done.returncode:
        err = done.stderr.decode(errors="replace").strip().splitlines()
        raise GitError(f"{what} failed: {err[-1] if err else f'exit {done.returncode}'}")
    return done.stdout.decode(errors="surrogateescape")


def default_branch(repo):
    """(the default branch's ref, its branch name), or (None, None) when none resolves."""
    ref = next((r for r in DEFAULTS if git(repo, "rev-parse", "-q", "--verify", r, missing=True) is not None), None)
    return ref, ref and git(repo, "rev-parse", "--abbrev-ref", ref).rstrip("\n").removeprefix("origin/")


def scan(clone, ref, since, base):
    """(the date of ref's tip in clone; {sha: (commit time, subject, the shas it reverts, the PR numbers it names)} of
    each commit on ref since since, oldest first, a merge naming none unless it merges a PR; {PR key of base: (sha,
    commit time) of its own commit, the oldest whose subject names it})."""
    head, tip = git(clone, "log", "-1", "--no-show-signature", "--format=%H%x1f%cs", ref).strip().split("\x1f")
    out = git(clone, "log", "--no-show-signature", "--encoding=UTF-8", "-z", f"--since-as-filter={since}",
              "--format=%H%x00%ct%x00%P%x00%s%x00%B", head).split("\0")
    log, own = {}, {}
    for sha, ct, parents, subject, body in reversed([out[i:i + 5] for i in range(0, len(out) - 4, 5)]):
        sync, ct = len(parents.split()) > 1 and not subject.startswith("Merge pull request #"), int(ct)
        log[sha] = (ct, subject, REVERT.findall(body), set() if sync else {int(n) for q, n in MENTION.findall(body) if not q})
        m = OWN.search(subject)
        key = m and f"{base}/pull/{int(m[1] or m[2])}"
        if m and (key not in own or ct < own[key][1]):
            own[key] = (sha, ct)
    return tip, log, own


def finding_origin(text):
    match = CLASS.match(text)
    return match[1] if match and match[1] in ORIGINS else None


def outcome_note(note):
    """Task, class, key and canonical PR if keyed by one, or None for an unclassified outcome."""
    text = note["text"]
    if note["tag"] == "outcome" and (match := CLASS.match(text)):
        if words := text[match.end():].split(maxsplit=1):
            key = words[0]
            return note["task"], match[1], key, keys.is_pr(key) and keys.change_key(key)


def outcomes(tasks, notes, errors):
    """The outcomes section and each merged task's Outcome."""
    effects.forget_context()
    pr = lambda t, field="pr": keys.change_key(t["fields"][field]) if keys.is_pr(t["fields"].get(field)) else None
    tasks, out, by_task = sorted(tasks, key=lambda t: t["id"]), [], {}
    rows = [(t, pr(t)) for t in tasks if t["state"] == "done" and pr(t)]
    rows += sorted({(None, p) for _, c, _, p in notes if p and c != "clean"} - {(None, k) for _, k in rows})
    for base in sorted({k.rpartition("/pull/")[0] for _, k in rows}):
        repo, group = base[len("https://github.com/"):], [(t, k) for t, k in rows if k.startswith(base + "/pull/")]
        clones = sorted({t["fields"]["repo"] for t, _ in group if t and t["fields"].get("repo")})
        clone, tip, log, own = None, None, {}, {}
        tail = "not scanned: " + (f"no clone at {shown(clones[0])}" if clones else "no clone known")
        try:
            for clone in [c for c in clones if os.path.isdir(c)]:
                try:
                    found = claim.github_repo_of(git(clone, "remote", "get-url", "--push", "origin").strip()
                                                 if "origin" in git(clone, "remote").split() else "")
                except GitError as e:  # not known to be this repo's clone: named, and the next one tried
                    errors.append(str(e))
                    found = "unreadable"
                if found == repo:
                    break
                tail = f"not scanned: origin of {shown(clone)} is {shown(found or 'none')}"
            else:
                clone = None
            ref, name = default_branch(clone) if clone else (None, None)
            if ref:
                tip, log, own = scan(clone, ref, min(t["created"] for t, _ in group if t), base)
                tail = f"from {shown('origin/' * ref.startswith('refs/remotes/') + name)} of {shown(clone)} at {tip}"
            elif clone:
                tail = f"not scanned: no default branch in {shown(clone)}"
                errors.append(f"{clone}: no default branch (origin/HEAD, origin/main, origin/master, main, master)")
        except GitError as e:
            tail = f"not scanned: git failed on {shown(clone)}"
            errors.append(str(e))
        state, kinds, listed = Counter(), Counter(), []
        for t, k in group:
            n, mine, on = int(k.rpartition("/")[2]), own.get(k) if t else None, [x for x in notes if t and x[0] == t["id"]]
            after = lambda ct: f", {(ct - mine[1]) // 86400} days after its merge"
            fixes = [f for f in tasks if pr(f, "repairs") == k and not (t and f["id"] == t["id"])]
            causes = [(next((c for _, c, key, _ in on if key == f["id"] and c != "clean"), None),
                       f"repaired by {shown(f['id'])}") for f in fixes]
            causes += [(c, shown(key) + (after(log[key][0]) if key in log and mine else "")) for _, c, key, p in on
                       if c != "clean" and not p and key not in {f["id"] for f in fixes}]
            causes += [(c, f"noted on {shown(i)}") for i, c, _, p in notes if p == k and c != "clean"]
            fixed, judged, cands = {own.get(pr(f), ("",))[0] for f in fixes}, {x[2] for x in on}, []
            for sha, (ct, subject, back, named) in log.items() if mine else ():
                revert = mine[0] in back
                if sha not in judged and (revert or n in named and ct >= mine[1] and sha not in (mine[0], *fixed)):
                    cands.append((ct, sha, "reverts it" if revert else f"names #{n}", subject))
            status = "escaped" if causes else "to judge" if cands else "not scanned" if tip is None else \
                "none found" if mine else "not on main"
            state[status] += 1
            classes = {c for c, _ in causes if c}
            kinds.update(classes)
            if t:
                incomplete = not mine or bool(cands) or any(c is None for c, _ in causes)
                by_task[t["id"]] = Outcome(bool(causes), classes, incomplete)
            m = t or keys.PR.fullmatch(next(key for _, c, key, p in notes if p == k and c != "clean"))  # as its first note typed it
            row = f"  {shown(t['id'])} {shown(t['fields']['pr'])}" if t else f"  - https://github.com/{m[1]}/{m[2]}/pull/{n}"
            listed += [(0, f"{row} escaped: " + (f"[{c}] " if c else "") + what) for c, what in causes]
            listed += [(1, f"{row} to judge: {sha} {kind}{after(ct)}: {shown(subject)}") for ct, sha, kind, subject in sorted(cands)]
            listed += [(2, f"{row} not on main")] if status == "not on main" else []
        out += [f"outcomes: {repo}, every merged PR on this ledger, {tail}", f"  {len(group)} merged: " + ", ".join(
            f"{state[s]} {s}" for s in ("escaped", *(("to judge", "none found", "not on main") if tip else ("not scanned",))))]
        out += [f"  by class: {', '.join(f'[{c}] {k}' for c, k in sorted(kinds.items()))}"] if kinds else []
        out += [line for _, line in sorted(listed, key=lambda x: x[0])]
    return out, by_task


def is_mistake_class(target):
    return target != "clean" and CLASS.fullmatch(f"[{target}]") is not None


def interventions(tasks, errors):
    """Each declaration's task, class and ordered pair of stamped builds."""
    for t in sorted(tasks, key=lambda t: t["id"]):
        value = t["fields"].get("intervention")
        if not value:
            continue
        parts = value.split(":")
        if len(parts) == 3:
            target, base, candidate = parts
            if is_mistake_class(target) and base != candidate \
                    and BUILD.fullmatch(base) and BUILD.fullmatch(candidate):
                yield t["id"], target, (base, candidate)
                continue
        errors.append(f"intervention on {shown(t['id'])} takes <class>:<baseline-build>:<candidate-build> "
                      "with a class other than clean and two distinct lowercase hex build IDs (7 to 64 digits)")


def attribution(merges):
    out = ["lead attribution:"]
    for task, merged in merges.items():
        build = merged.build()
        if build in ("untracked", "mixed", "unknown build"):
            out.append(f"  {shown(task)} excluded from build comparisons: {build}")
        for launch in merged.launches:
            settings = " ".join(f"{key}={shown(value)}" for key, value in zip(LAUNCH_FIELDS, launch))
            out.append(f"  {shown(task)} {settings}")
    return out


def task_costs(ids, merges, units):
    """Human asks through merge and the median weighted tokens of available transcripts for those tasks."""
    human = [merges[tid].human_asks for tid in ids]
    used = [units[tid] for tid in ids if units[tid] is not None]
    med = f"{statistics.median(used) / 1e6:.1f}M" if used else "unavailable"
    return [f"human asks {sum(human)} on {sum(bool(count) for count in human)}/{len(ids)} tasks",
            f"weighted tokens median {med} ({len(used)}/{len(ids)} tasks)"]


def comparison(task, target, builds, groups, merges, results, lessons, units):
    out = [f"intervention: {shown(task)} [{target}], merged tasks in this report"]
    if not groups:
        return out + ["  no merged tasks in this period"]
    target_lessons = lessons.get(target, set())
    for repo, by_build in sorted(groups.items()):
        out.append(f"  {shown(repo)}")
        for label, build in zip(("baseline", "candidate"), builds):
            ids = by_build.get(build, [])
            n = len(ids)
            out.append(f"    {label} {build}: {n} merged" + (": " + ", ".join(map(shown, ids)) if n else ""))
            if not n:
                out.append("      no comparison data")
                continue
            seen = len(target_lessons.intersection(ids))
            escaped = sum(target in results[tid].classes for tid in ids)
            all_escaped = sum(results[tid].escaped for tid in ids)
            incomplete = sum(results[tid].incomplete for tid in ids)
            out.append(f"      [{target}] lessons {seen}/{n}, confirmed escapes {escaped}/{n}, "
                       f"all known escapes {all_escaped}/{n}, incomplete outcome coverage {incomplete}/{n}")
            out.extend(f"      {line}" for line in task_costs(ids, merges, units))
        reasons = ("untracked", "mixed", "unknown build")
        excluded = [f"{len(by_build.get(reason, []))} {reason}" for reason in reasons]
        other = sum(len(ids) for build, ids in by_build.items() if build not in (*reasons, *builds))
        out.append(f"    excluded: {', '.join(excluded)}, {other} other build")
    return out


def recurring(cohort, results, lessons):
    """(class, the tasks it affected, how many escaped with it) for each class on two or more of cohort's tasks, most
    escapes first."""
    cohort, escaped = set(cohort), defaultdict(set)
    for tid in cohort:
        for target in results[tid].classes:
            escaped[target].add(tid)
    found = [(target, cohort.intersection(lessons.get(target, ())) | escaped[target], len(escaped[target]))
             for target in (lessons.keys() | set(escaped)) - {"clean"}]
    return sorted((row for row in found if len(row[1]) >= 2), key=lambda row: (-row[2], -len(row[1]), row[0]))


def coverage(cohort, results):
    return f"{len(cohort)} merged, incomplete outcome coverage {sum(results[t].incomplete for t in cohort)}/{len(cohort)}"


def opportunities(groups, merges, results, lessons, units, declared):
    """Per repo, classes affecting two or more tasks and any declared comparison of their recurrence."""
    attempts, out = defaultdict(list), []
    for task, target, builds in declared:
        attempts[target].append((task, builds))
    for repo, by_build in sorted(groups.items()):
        cohort = {tid for ids in by_build.values() for tid in ids}
        affected = recurring(cohort, results, lessons)
        if affected:
            out.append(f"  {shown(repo)}: {coverage(cohort, results)}")
        for target, ids, escapes in affected:
            out += [f"    [{target}] {len(ids)}/{len(cohort)} affected, confirmed escapes {escapes}",
                    f"      tasks: {', '.join(map(shown, sorted(ids)))}"]
            out.extend(f"      {line}" for line in task_costs(ids, merges, units))
            if target not in attempts:
                out.append("      no intervention recorded")
            for task, builds in attempts.get(target, ()):
                arms = []
                for label, build in zip(("baseline", "candidate"), builds):
                    seen = by_build.get(build, ())
                    rate = f"{len(ids.intersection(seen))}/{len(seen)} affected" if seen else "no data"
                    arms.append(f"{label} {build} {rate}")
                out.append(f"      intervention {shown(task)}: {', '.join(arms)}")
    return ["improvement opportunities:", *out] if out else []


def measure(root, days, errors):
    """The Measured work of the ledger at root in the last days; errors gains each source that could not be read."""
    since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - days * 86400))
    tasks = ledger(root, "board", "--all")["tasks"]
    history, log = histories(root)
    merges, unknown, malformed = {}, [], []
    for t in tasks:
        if t["state"] == "done" and keys.is_pr(t["fields"].get("pr")) and t["updated"] >= since:
            try:
                found = merge(t["id"], history[t["id"]], t["fields"]["pr"], since)
                if found and found.at >= since:
                    merges[t["id"]] = found
            except Unread as e:
                errors.append(str(e))
                unknown.append(t["id"])
    merges = dict(sorted(merges.items(), key=lambda kv: (kv[1].at, kv[0])))
    recalled = ledger(root, "recall", "--tag", "lesson", "--tag", "outcome", "--tag", "send-back", "--tag", "open_risk")
    lessons, unclassified = defaultdict(set), []
    for n in recalled["notes"]:
        if n["tag"] == "lesson":
            match = CLASS.match(n["text"])
            if n["at"] >= since:
                unclassified.append(not match)
            if match and n["task"] in merges:
                lessons[match[1]].add(n["task"])
    sections, results = outcomes(tasks, list(filter(None, map(outcome_note, recalled["notes"]))), errors)
    return Measured(since, tasks, merges, unknown, recalled, lessons, unclassified, sections, results,
                    list(interventions(tasks, malformed)), malformed, history, log)


def report(days):
    root = os.environ.get("LEDGER_DIR") or ""
    if not root:
        raise Unread("LEDGER_DIR is not set")
    if not (Path(root) / "events.jsonl").is_file():
        raise Unread(f"no ledger at {shown(root)}: it holds no events.jsonl")
    errors = []
    m = measure(root, days, errors)
    by_id, merges = {t["id"]: t for t in m.tasks}, m.merges
    merged = [by_id[tid] for tid in merges]
    out = [f"cos report: ledger {shown(Path(root).name)}, the last {days} days", f"merged: {len(merged)} tasks"
           + (f", and {len(m.unknown)} done whose merge time is unknown: {', '.join(map(shown, m.unknown))}" if m.unknown else "")]
    out += [f"  {shown(t['id'])} {shown(t['fields']['pr'])} {shown(t['title'])}" for t in merged]
    counts, partial = asks([t["id"] for t in merged], errors)
    out += ranked("reviewer asks per merged task" + partial, counts) if counts is not None else \
        ["reviewer asks per merged task" + partial]
    units = {t["id"]: tokens(t["fields"], errors) for t in merged}
    gone = sorted(task for task, n in units.items() if n is None)
    out += ranked("tokens per merged task (input x1, cache write x1.25, cache read x0.1, output x5)",
                  {task: n for task, n in units.items() if n is not None}, lambda n: f"{n / 1e6:.1f}M")
    out += [f"  not in reach: {', '.join(map(shown, gone))}"] if gone else []
    classes = defaultdict(list)
    for n, target, _ in classed(m.recalled, root):
        if target and n["at"] >= m.since:
            classes[target].append(n)
    out.append(f"lessons: {len(m.unclassified)} recorded, {sum(m.unclassified)} with no class")
    for name, found in sorted(classes.items()):
        on = sorted({n["task"] for n in found})
        if len(on) >= 2:
            out.append(f"  [{name}] on {len(on)} tasks: {', '.join(map(shown, on))}")
            out += [f"    {shown(n['task'])}: {shown(n['text'])}" for n in found]
    findings = [n for n in m.recalled["notes"] if n["tag"] in ("open_risk", "send-back")]
    by = {"open_risk": Counter(), "send-back": Counter()}  # {tag: {origin, None when none or unknown: findings}}
    for n in findings:
        if n["at"] >= m.since:
            by[n["tag"]][finding_origin(n["text"])] += 1
    left, sent = by["open_risk"], by["send-back"]
    out.append(f"findings by origin: {sum(left.values())} left open, {sum(sent.values())} sent back, "
               f"{left[None] + sent[None]} with no or an unknown origin")
    out += [f"  {o}: {left[o]} open, {sent[o]} sent back" for o in ORIGINS]
    fixes = [t for t in m.tasks if t["fields"].get("repairs")]
    out.append(f"repairs: {len(fixes)} tasks")
    for t in sorted(fixes, key=lambda t: t["id"]):
        key = keys.change_key(t["fields"]["repairs"]) if keys.is_pr(t["fields"]["repairs"]) else None
        built = sorted(o["id"] for o in m.tasks if key and o["id"] != t["id"] and o["fields"].get("pr")
                       and keys.change_key(o["fields"]["pr"]) == key)
        out.append(f"  {shown(t['id'])} repairs {shown(t['fields']['repairs'])}, "
                   + ("no PR URL" if not key else "built by " + (", ".join(map(shown, built)) or "no task on this ledger")))
        out += [f"    {shown(b)} left open: {shown(n['text'])}" for b in built for n in findings
                if n["task"] == b and n["tag"] == "open_risk"]
    out += m.sections
    if merges and (m.declared or any(merged.launches for merged in merges.values())):
        out += attribution(merges)
    groups = defaultdict(lambda: defaultdict(list))
    for t in merged:
        _, (owner, repo, _) = keys.change_ref(t["fields"]["pr"])
        groups[f"{owner}/{repo}"][merges[t["id"]].build()].append(t["id"])
    for task, target, builds in m.declared:
        out += comparison(task, target, builds, groups, merges, m.results, m.lessons, units)
    out += opportunities(groups, merges, m.results, m.lessons, units, m.declared)
    return out, errors + m.malformed


def classed(recalled, folder):
    """(note, its class or None, the change it counts for) for each lesson, and each outcome but a clean one. A PR has one
    identity across ledgers; work with no change key is the ledger's and task's."""
    for note in recalled["notes"]:
        target = pr = None
        if note["tag"] == "outcome":
            _, target, _, pr = outcome_note(note) or (None,) * 4
        elif note["tag"] != "lesson":
            continue
        elif match := CLASS.match(note["text"]):
            target = match[1]
        if target != "clean" or note["tag"] == "lesson":
            yield note, target, pr or keys.change_key(recalled["tasks"][note["task"]]["pr"]) or (folder, note["task"])


def by_class(rows):
    """(class, its changes with a lesson, its changes with an outcome) for classed's rows, most escapes first."""
    found = defaultdict(lambda: (set(), set()))
    for note, target, change in rows:
        if target and target != "clean":
            found[target][note["tag"] == "outcome"].add(change)
    return sorted(((c, *sets) for c, sets in found.items()), key=lambda row: (-len(row[2]), -len(row[1] | row[2]), row[0]))


def evidence(rows):
    """The newest notes behind the top classes of rows, one ledger's."""
    out = [f"notes of this ledger, the last {SWEEP_DAYS} days: its top {TOP_CLASSES} classes, the {TOP_NOTES} newest "
           f"notes of each, {NOTE_CHARS} characters a note"]
    said = defaultdict(list)
    for note, target, _ in rows:
        said[target].append(note)
    top = sorted((-len(escapes), -len({n["task"] for n in said[target]}), target) for target, _, escapes in by_class(rows))
    for escapes, tasks, target in top[:TOP_CLASSES]:
        out.append(f"  [{target}] on {-tasks} tasks, {-escapes} confirmed escapes")
        newest = sorted(said[target], key=lambda n: -n["seq"])[:TOP_NOTES]
        out += [f"    {n['at'][:10]} {shown(n['task'])} {n['tag']}: {shown(n['text'][:NOTE_CHARS])}" for n in newest]
    return out


def sweep():
    """(the lines --all prints, the notes of LEDGER_DIR's ledger or why there are none). The notes name tasks, so only
    the rsi teammate's prompt takes them (cos/teammate.py)."""
    here = os.environ.get("LEDGER_DIR")
    try:
        mine = here and identity(f"{here}/events.jsonl")
    except OSError:
        mine = None
    why = "LEDGER_DIR names no ledger" if here else "LEDGER_DIR is not set"
    notes = [f"notes of the asking ledger: absent, {why}"]
    rows, findings, compared, malformed, seen, recent = [], Counter(), Counter(), 0, set(), []
    for folder in effects.ledgers()[1]:
        this = identity(f"{folder}/events.jsonl")
        if this in seen:
            continue
        seen.add(this)
        errors = []
        m = measure(folder, SWEEP_DAYS, errors)
        held = {(e["seq"], tid): e.get("text") or "" for tid, events in m.history.items() for e in events}
        last = max((seq for seq, _ in held), default=0)
        if m.log != this or not all(held.get((n["seq"], n["task"]), "").endswith(n["text"]) for n in m.recalled["notes"]
                                    if n["seq"] <= last):
            raise Unread(f"{folder} was replaced while it was read")  # its notes could pass for the asker's
        found = list(classed(m.recalled, folder))
        rows += found
        findings.update((n["tag"], finding_origin(n["text"]) or "unclassified") for n in m.recalled["notes"]
                        if n["tag"] in ("send-back", "open_risk"))
        compared.update(target for _, target, _ in m.declared)
        malformed += len(m.malformed)
        label = f"ledger {len(seen)}"
        if this == mine:
            label += " (this ledger)"
            fresh = [row for row in found if row[1] not in (None, "clean") and row[0]["at"] >= m.since and row[0]["seq"] <= last]
            notes = evidence(fresh) if fresh else \
                [f"notes of this ledger: absent, it has no classed note in the last {SWEEP_DAYS} days"]
        unread = len(errors) - len(m.unknown)
        recent.append(f"  {label}: {coverage(m.merges, m.results)}, {len(m.unclassified)} lessons, "
                      f"{sum(m.unclassified)} with no class"
                      + (f", {len(m.unknown)} more with an unknown merge time" if m.unknown else "")
                      + (f", {unread} failed clone reads" if unread else ""))
        recent += [f"    [{target}] {len(ids)} affected, confirmed escapes {escapes}"
                   for target, ids, escapes in recurring(m.merges, m.results, m.lessons)]
    missing = Counter(note["tag"] for note, target, _ in rows if not target)
    out = [f"cos report: {len(seen)} ledgers, all recorded work including open tasks",
           f"unclassified lessons {missing['lesson']}, unclassified outcomes {missing['outcome']}"]
    for target, lessons, escapes in by_class(rows):
        changes = lessons | escapes
        repos = {ref[1][:2] for change in changes if (ref := keys.change_ref(change))}
        out.append(f"  [{target}] {len(changes)} affected, {len(repos)} repos, {len(lessons)} with lessons, "
                   f"{len(escapes)} with confirmed escapes")
    out += [f"  {tag} [{origin}] {count}" for (tag, origin), count in sorted(findings.items())]
    out += [f"  intervention [{target}] {count}" for target, count in sorted(compared.items())]
    out += [f"  malformed interventions {malformed}"] if malformed else []
    return [*out, f"each ledger, the last {SWEEP_DAYS} days, with its classes on two or more merged tasks:", *recent], notes


def main(argv, notes=False):
    """cos report; notes adds the asking ledger's to --all's, for the rsi teammate's sweep (cos/teammate.py)."""
    days = 7
    if argv[:1] == ["--since"] and len(argv) == 2 and re.fullmatch(r"[1-9][0-9]{0,4}", argv[1]):
        days = int(argv[1])
    elif argv and argv != ["--all"]:
        print(USAGE, file=sys.stderr)
        return 2
    try:
        if argv == ["--all"]:
            counts, behind = sweep()
            out, errors = counts + behind * notes, []
        else:
            out, errors = report(days)
    except (OSError, Unread) as e:
        print(f"cos report: {shown(e)}", file=sys.stderr)
        return 1
    print("\n".join(out))
    for e in errors:
        print(f"cos report: {shown(e)}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
