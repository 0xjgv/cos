#!/usr/bin/env python3
"""cos report: how the leads of one ledger did in the last days, read from the ledger, the reviewer logs and the lead
transcripts on this machine.

  cos report [--since <days> | --all]

--all summarizes tagged evidence across the local ledgers without including task names, repo names or note bodies.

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
Tasks with RSI proposal fields appear regardless of date, with their current recorded stage and method counts.
The report checks required fields and matching interventions. It records no decisions and verifies no references.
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
LAUNCH_FIELDS = ("cos_build", "terms_digest", "model", "effort", "harness")
RSI_METHOD = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
RSI_PLAN = ("rsi_evidence", "rsi_hypothesis", "rsi_change", "rsi_baseline", "rsi_test", "rsi_guard", "rsi_rollback")
RSI_REFS = ("rsi_eval", "rsi_decision", "rsi_result")
RSI_REQUIRED = ("rsi", "rsi_method", *RSI_PLAN)
RSI_FIELDS = frozenset((*RSI_REQUIRED, "rsi_stage", *RSI_REFS))
RSI_PENDING = ("proposed", "evaluated", "approved", "observing")
RSI_RESULTS = ("effective", "ineffective", "inconclusive", "retained", "retired")
RSI_STAGES = (*RSI_PENDING, *RSI_RESULTS, "rejected")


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


class Unread(Exception):
    pass


class GitError(Exception):
    """A git read that failed or timed out."""


def shown(text):
    """text on one line: as typed when every character prints, else quoted and escaped."""
    text = str(text)
    return text if text.isprintable() else json.dumps(text)


def ledger(*args, directory=None):
    """ledger <args> --json, read; Unread with ledger's own error when it fails."""
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    if directory:
        env["LEDGER_DIR"] = directory
    ok, output, error = effects.run("ledger", *args, "--json", env=env)
    try:
        if ok:
            return json.loads(output)
    except ValueError:
        pass
    raise Unread(f"ledger {' '.join(args)} failed: {error.strip() or output.strip() or 'no output'}")


def merge(task, url, since):
    """The first move into done for url's PR, with lead settings and human asks through that move. Unread when
    ledger show names something else (an all-digit task name reads as an inbox item) or no such move is in the
    history. None when the last move into done and PR change both predate the window and there is no such move."""
    shown_task, state, pr, key = ledger("show", task), "todo", None, keys.change_key(url)
    done_at = pr_at = pending = ""
    current, launches, untracked, human_asks = {}, set(), False, 0
    if shown_task.get("id") != task or not isinstance(shown_task.get("history"), list):
        raise Unread(f"ledger show {task} names no task {task}, so its merge time is unknown")
    for e in shown_task["history"]:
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


def proposals(tasks, declared, errors):
    """Yield (task, failure class, method, current stage) for each valid RSI proposal."""
    targets = {tid: target for tid, target, _ in declared}
    candidates = (task for task in tasks if not RSI_FIELDS.isdisjoint(task["fields"]))
    for task in sorted(candidates, key=lambda t: t["id"]):
        fields = task["fields"]
        tid = task["id"]
        where = f"RSI proposal on {shown(tid)}"
        stage = fields.get("rsi_stage", "proposed")
        if stage not in RSI_STAGES:
            errors.append(f"{where}: invalid rsi_stage {shown(stage)}")
            continue
        required = list(RSI_REQUIRED)
        if stage not in ("proposed", "rejected"):
            required.append("rsi_eval")
        if stage not in ("proposed", "evaluated"):
            required.append("rsi_decision")
        if stage in RSI_RESULTS:
            required.append("rsi_result")
        missing = [k for k in required if not fields.get(k, "").strip()]
        if missing:
            errors.append(f"{where}: missing {', '.join(missing)}")
            continue
        target, method = fields["rsi"], fields["rsi_method"]
        if not is_mistake_class(target):
            errors.append(f"{where}: invalid rsi class {shown(target)}")
        elif not RSI_METHOD.fullmatch(method):
            errors.append(f"{where}: invalid rsi_method {shown(method)}")
        elif stage in ("observing", *RSI_RESULTS) and targets.get(tid) != target:
            errors.append(f"{where}: requires a valid intervention for [{target}] at {stage}")
        else:
            yield task, target, method, stage


def method_summary(by_stage):
    """One denominator per method across all recorded proposal stages."""
    methods = defaultdict(Counter)
    for (_, method, stage), count in by_stage.items():
        methods[method][stage] += count
    out = []
    for method, stages in sorted(methods.items()):
        n = sum(stages.values())
        counts = {
            "effective": stages["effective"] + stages["retained"],
            "ineffective": stages["ineffective"], "inconclusive": stages["inconclusive"],
            "pending": sum(stages[stage] for stage in RSI_PENDING),
            "retired": stages["retired"], "rejected": stages["rejected"],
        }
        rates = ", ".join(f"{key} {count}/{n}" for key, count in counts.items())
        status = ", ".join(f"{stage} {stages[stage]}" for stage in RSI_STAGES if stages[stage])
        out += [f"  {shown(method)}: {n} {'proposal' if n == 1 else 'proposals'}, {rates}", f"    stages: {status}"]
    return ["rsi methods:", *out] if out else []


def proposal_section(tasks, declared, errors):
    counts = Counter()
    out = ["rsi proposals:"]
    for task, target, method, stage in proposals(tasks, declared, errors):
        counts[target, method, stage] += 1
        fields = task["fields"]
        out.append(f"  {shown(task['id'])} [{target}] method={method} stage={stage}")
        for group in (RSI_PLAN[:3], RSI_PLAN[3:], RSI_REFS):
            if details := " ".join(f"{key}={shown(fields[key])}" for key in group if fields.get(key)):
                out.append(f"    {details}")
    return out + method_summary(counts) if counts else []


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


def opportunities(groups, merges, results, lessons, units, declared):
    """Per repo, classes affecting two or more tasks and any declared comparison of their recurrence."""
    attempts, out = defaultdict(list), []
    for task, target, builds in declared:
        attempts[target].append((task, builds))
    for repo, by_build in sorted(groups.items()):
        cohort = {tid for ids in by_build.values() for tid in ids}
        escaped = defaultdict(set)
        for tid in cohort:
            for target in results[tid].classes:
                escaped[target].add(tid)
        affected = {}
        for target in (lessons.keys() | escaped.keys()) - {"clean"}:
            ids = cohort.intersection(lessons.get(target, ())) | escaped[target]
            if len(ids) >= 2:
                affected[target] = ids
        if not affected:
            continue
        n = len(cohort)
        incomplete = sum(results[tid].incomplete for tid in cohort)
        out.append(f"  {shown(repo)}: {n} merged, incomplete outcome coverage {incomplete}/{n}")
        for target in sorted(affected, key=lambda c: (-len(escaped[c]), -len(affected[c]), c)):
            ids = affected[target]
            out += [f"    [{target}] {len(ids)}/{n} affected, confirmed escapes {len(escaped[target])}",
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


def report(days):
    root = os.environ.get("LEDGER_DIR") or ""
    if not root:
        raise Unread("LEDGER_DIR is not set")
    if not (Path(root) / "events.jsonl").is_file():
        raise Unread(f"no ledger at {shown(root)}: it holds no events.jsonl")
    since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - days * 86400))
    tasks = ledger("board", "--all")["tasks"]
    errors, merges, unknown = [], {}, []
    for t in tasks:
        if t["state"] == "done" and keys.is_pr(t["fields"].get("pr")) and t["updated"] >= since:
            try:
                found = merge(t["id"], t["fields"]["pr"], since)
                if found and found.at >= since:
                    merges[t["id"]] = found
            except Unread as e:
                errors.append(str(e))
                unknown.append(t["id"])
    merged = sorted((t for t in tasks if t["id"] in merges), key=lambda t: (merges[t["id"]].at, t["id"]))
    out = [f"cos report: ledger {shown(Path(root).name)}, the last {days} days", f"merged: {len(merged)} tasks"
           + (f", and {len(unknown)} done whose merge time is unknown: {', '.join(map(shown, unknown))}" if unknown else "")]
    out += [f"  {shown(t['id'])} {shown(t['fields']['pr'])} {shown(t['title'])}" for t in merged]
    counts, partial = asks([t["id"] for t in merged], errors)
    out += ranked("reviewer asks per merged task" + partial, counts) if counts is not None else \
        ["reviewer asks per merged task" + partial]
    units = {t["id"]: tokens(t["fields"], errors) for t in merged}
    gone = sorted(task for task, n in units.items() if n is None)
    out += ranked("tokens per merged task (input x1, cache write x1.25, cache read x0.1, output x5)",
                  {task: n for task, n in units.items() if n is not None}, lambda n: f"{n / 1e6:.1f}M")
    out += [f"  not in reach: {', '.join(map(shown, gone))}"] if gone else []
    recalled = ledger("recall", "--tag", "lesson", "--tag", "outcome", "--tag", "open_risk", "--tag", "send-back")["notes"]
    said = [n for n in recalled if n["tag"] in ("lesson", "outcome")]
    findings = [n for n in recalled if n["tag"] in ("open_risk", "send-back")]
    classes, lessons = defaultdict(list), defaultdict(set)
    outcome_rows = []
    lesson_count = unclassified_lessons = 0
    for n in said:
        if n["tag"] == "lesson":
            match = CLASS.match(n["text"])
            if n["at"] >= since:
                lesson_count += 1
                unclassified_lessons += not match
            if not match:
                continue
            target = match[1]
            if n["task"] in merges:
                lessons[target].add(n["task"])
        elif parsed := outcome_note(n):
            outcome_rows.append(parsed)
            target = parsed[1]
            if target == "clean":
                continue
        else:
            continue
        if n["at"] >= since:
            classes[target].append(n)
    out.append(f"lessons: {lesson_count} recorded, {unclassified_lessons} with no class")
    for name, found in sorted(classes.items()):
        on = sorted({n["task"] for n in found})
        if len(on) >= 2:
            out.append(f"  [{name}] on {len(on)} tasks: {', '.join(map(shown, on))}")
            out += [f"    {shown(n['task'])}: {shown(n['text'])}" for n in found]
    by = {"open_risk": Counter(), "send-back": Counter()}  # {tag: {origin, None when none or unknown: findings}}
    for n in findings:
        if n["at"] >= since:
            by[n["tag"]][finding_origin(n["text"])] += 1
    left, sent = by["open_risk"], by["send-back"]
    out.append(f"findings by origin: {sum(left.values())} left open, {sum(sent.values())} sent back, "
               f"{left[None] + sent[None]} with no or an unknown origin")
    out += [f"  {o}: {left[o]} open, {sent[o]} sent back" for o in ORIGINS]
    fixes = [t for t in tasks if t["fields"].get("repairs")]
    out.append(f"repairs: {len(fixes)} tasks")
    for t in sorted(fixes, key=lambda t: t["id"]):
        key = keys.change_key(t["fields"]["repairs"]) if keys.is_pr(t["fields"]["repairs"]) else None
        built = sorted(o["id"] for o in tasks if key and o["id"] != t["id"] and o["fields"].get("pr")
                       and keys.change_key(o["fields"]["pr"]) == key)
        out.append(f"  {shown(t['id'])} repairs {shown(t['fields']['repairs'])}, "
                   + ("no PR URL" if not key else "built by " + (", ".join(map(shown, built)) or "no task on this ledger")))
        out += [f"    {shown(b)} left open: {shown(n['text'])}" for b in built for n in findings
                if n["task"] == b and n["tag"] == "open_risk"]
    sections, results = outcomes(tasks, outcome_rows, errors)
    out += sections
    declared = list(interventions(tasks, errors))
    if merges and (declared or any(m.launches for m in merges.values())):
        out += attribution({t["id"]: merges[t["id"]] for t in merged})
    groups = defaultdict(lambda: defaultdict(list))
    for t in merged:
        _, (owner, repo, _) = keys.change_ref(t["fields"]["pr"])
        tid = t["id"]
        groups[f"{owner}/{repo}"][merges[tid].build()].append(tid)
    for task, target, builds in declared:
        out += comparison(task, target, builds, groups, merges, results, lessons, units)
    out += opportunities(groups, merges, results, lessons, units, declared)
    out += proposal_section(tasks, declared, errors)
    return out, errors


def sweep():
    """All recorded evidence, including work in progress. A PR has one identity across ledgers."""
    _, dirs = effects.ledgers()
    lessons, escapes = defaultdict(set), defaultdict(set)
    findings, missing = Counter(), Counter()
    stages, errors = Counter(), []
    seen = set()
    for folder in dirs:
        stat = os.stat(folder)
        identity = stat.st_dev, stat.st_ino
        if identity in seen:
            continue
        seen.add(identity)
        tasks = ledger("board", "--all", directory=folder)["tasks"]
        stages.update((target, method, stage) for _, target, method, stage
                      in proposals(tasks, interventions(tasks, errors), errors))
        data = ledger("recall", "--tag", "lesson", "--tag", "outcome", "--tag", "send-back", "--tag", "open_risk",
                      directory=folder)
        for note in data["notes"]:
            tag, text, tid = note["tag"], note["text"], note["task"]
            if tag in ("send-back", "open_risk"):
                findings[tag, finding_origin(text) or "unclassified"] += 1
                continue
            if tag == "outcome":
                parsed = outcome_note(note)
                if not parsed:
                    missing[tag] += 1
                    continue
                _, target, _, pr = parsed
            elif match := CLASS.match(text):
                target, pr = match[1], None
            else:
                missing[tag] += 1
                continue
            if target == "clean":
                continue
            change = pr or keys.change_key(data["tasks"][tid]["pr"]) or (folder, tid)
            (lessons if tag == "lesson" else escapes)[target].add(change)
    out = [f"cos report: {len(seen)} ledgers, all recorded work including open tasks",
           f"unclassified lessons {missing['lesson']}, unclassified outcomes {missing['outcome']}"]
    affected = {target: lessons[target] | escapes[target] for target in lessons.keys() | escapes.keys()}
    for target in sorted(affected, key=lambda c: (-len(escapes[c]), -len(affected[c]), c)):
        changes = affected[target]
        repos = {ref[1][:2] for change in changes if (ref := keys.change_ref(change))}
        out.append(f"  [{target}] {len(changes)} affected, {len(repos)} repos, {len(lessons[target])} with lessons, "
                   f"{len(escapes[target])} with confirmed escapes")
    out.extend(f"  {tag} [{origin}] {count}" for (tag, origin), count in sorted(findings.items()))
    out.extend(f"  [{target}] {method} {stage} {count}" for (target, method, stage), count in sorted(stages.items()))
    return out + method_summary(stages), errors


def main(argv):
    days = 7
    if argv[:1] == ["--since"] and len(argv) == 2 and re.fullmatch(r"[1-9][0-9]{0,4}", argv[1]):
        days = int(argv[1])
    elif argv and argv != ["--all"]:
        print(USAGE, file=sys.stderr)
        return 2
    try:
        out, errors = sweep() if argv == ["--all"] else report(days)
    except (OSError, Unread) as e:
        print(f"cos report: {shown(e)}", file=sys.stderr)
        return 1
    print("\n".join(out))
    for e in errors:
        print(f"cos report: {shown(e)}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
