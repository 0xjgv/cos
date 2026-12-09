"""Subprocess, git, ledger, Rex and Reason helpers and the WAKE packet's fallback, shared by
cos/durable and the CLI's scripts; it imports neither."""
import fcntl
import json
import os
import re
import shlex
import stat
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

import change
import keys
import leadpane
import prstate
from claim import end_mark, github_repo, state_root
from identities import OWNER, as_conversation, owner_hash, worker_conversation

REASON = os.environ.get("REASON_NETWORK") or str(Path.home() / ".reason/bin/reason-network")


def minutes(name, default):
    return int(os.environ.get(name) or default) * 60


HUNG_S = minutes("COS_HUNG_MIN", 30)
STALLED_S = minutes("COS_STALLED_MIN", 120)
PANE_READ_S = 10


def run(*command, env=None, timeout=None):
    try:
        done = subprocess.run(command, capture_output=True, text=True, stdin=subprocess.DEVNULL, env=env,
                              timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, "", str(exc)
    return done.returncode == 0, done.stdout, done.stderr


def pr_state(url, timeout=30):
    """The PR's state on GitHub, OPEN, MERGED or CLOSED; None when it cannot be read."""
    s = change.read([url], timeout=timeout)[url]
    return s["state"] if s and s["state"] in ("OPEN", "MERGED", "CLOSED") else None


def request_reviewers(pr, number, who, timeout=None):
    ref = keys.change_ref(pr)
    if not ref or ref[0] != "pr":
        return False
    owner, repo, _ = ref[1]
    args = [a for r in who for a in ("-f", f"reviewers[]={r}")]
    return run(str(Path(__file__).resolve().parent / "cos-gh"), pr, "api", "-X", "POST",
               f"repos/{owner}/{repo}/pulls/{number}/requested_reviewers", *args, timeout=timeout)[0]


def ledger_key(key):
    """key as ledger --key takes it: each character a key may not hold made -, cut to 128."""
    return re.sub(r"[^A-Za-z0-9._:/@#+=-]", "-", key)[:128]


def ask(task, text, to, key, env=None, timeout=None):
    """ledger ask with an idempotency key, so a repeated ask reuses its open item; its number, or None."""
    key = ledger_key(key)
    ok, out, err = run("ledger", "ask", task, text, "--to", to, "--as", "heartbeat", "--json", "--key", key,
                       env=env, timeout=timeout)
    try:
        item = json.loads(out) if ok else {}
        return int(item.get("n") or item.get("seq"))
    except (ValueError, TypeError, AttributeError):
        print(f"cos: ledger ask {task} --to {to} failed: {err.strip()}", file=sys.stderr)
        return None


def ci_round(m, pr, owner, s):
    """The CI round a wake of s counts: after m, the round its owner last counted, one more when the new head
    shares a named failed check with m's, else 1; m itself at m's head; None for a wake with no ci-failed flag."""
    if "ci-failed" not in s["flags"]:
        return None
    m = m if m and m.get("owner") == owner else None
    if m and m["sha"] == s["sha"]:
        return m
    failed = sorted({c["name"] for c in s["checks"]["failed"]})
    k = m["round"] + 1 if m and (set(m["failed"]) & set(failed)) - {"checks failed"} else 1
    return {"pr": pr, "owner": owner, "sha": s["sha"], "failed": failed, "round": k}


GIT_S = 30


def git(where, *args):
    return run("git", "-C", where, *args, env=dict(os.environ, GIT_TERMINAL_PROMPT="0"), timeout=GIT_S)


def main_checkout(where):
    ok, out, _ = git(where, "rev-parse", "--path-format=absolute", "--git-common-dir") if where else (False, "", "")
    return str(Path(out.strip()).parent) if ok and out.strip() else None


@contextmanager
def root_lock(root):
    """Holds <root>/.git/cos-root.lock, so two callers changing one root take turns."""
    with open(Path(root) / ".git" / "cos-root.lock", "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


@contextmanager
def deliver_lock(ledger, wait=True):
    """Holds <ledger>/deliver.lock, which every send of an inbox item's text takes, so two runs never both send it;
    with wait false, raises BlockingIOError while another run holds it."""
    with open(Path(ledger) / "deliver.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX if wait else fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def refresh_includes(t):
    """Reruns wt-impl for the lead's worktree, which recopies the root's updated include files."""
    f = t.get("fields") or {}
    wt, branch = f.get("worktree") or "", f.get("branch") or ""
    if not (wt and branch and Path(wt).is_dir()):
        return
    root = main_checkout(wt)
    if root is None:
        return
    try:
        with root_lock(root):
            done = subprocess.run(["wt-impl", branch], cwd=root, capture_output=True, text=True,
                                  stdin=subprocess.DEVNULL, timeout=120)
            err = "" if done.returncode == 0 else done.stderr.strip()[-300:] or f"exit {done.returncode}"
    except (OSError, subprocess.TimeoutExpired) as exc:
        err = str(exc)
    if err:
        print(f"cos: {t.get('id')}: wt-impl {branch} failed in {root}: {err}", file=sys.stderr)


def read_json(check, *command, env=None, timeout=None):
    ok, out, _ = run(*command, env=env, timeout=timeout)
    try:
        data = json.loads(out) if ok else None
    except ValueError:
        return None
    return data if data is not None and check(data) else None


def ledger_dir(d):
    """Whether d, a Path in a state root, is a ledger directory: a named folder holding events.jsonl. Raises OSError
    when d cannot be read, a link that loops or leads nowhere included."""
    return not d.name.startswith(".") and stat.S_ISDIR(d.stat().st_mode) and (d / "events.jsonl").exists()


def ledgers(root=None):
    """(the state root, or root, each ledger directory under it: ledger_dir, of the entries is_dir reads as folders,
    so a link that loops or leads nowhere is skipped, as is an entry gone, or whose path came to pass through a file,
    before ledger_dir reads it)."""
    def found(d):
        try:
            return ledger_dir(d)
        except (FileNotFoundError, NotADirectoryError):
            return False
    root = root or state_root()
    dirs = sorted(d for d in Path(root).iterdir() if d.is_dir() and found(d)) if Path(root).is_dir() else []
    return root, [f"{root}/{d.name}" for d in dirs]


def watched(ledger):
    """Whether ledger is one of the ledgers cos watchdog --auto rings: ledgers() under the state root `cos serve`
    reads, COS_STATE or else XDG's, whatever LEDGER_DIR names (profiles.state_root), by the folder its path names.
    False for a ledger outside it, or a state root that cannot be listed."""
    import profiles  # here, not at the top: only a ring that reached no chief asks
    try:
        found = ledgers(profiles.state_root())[1]
    except OSError:
        return False
    for d in found:
        try:
            if os.path.samefile(d, ledger):
                return True
        except OSError:
            continue
    return False


BOARD_S = 20


def read_board(env=None, timeout=BOARD_S):
    return read_json(lambda b: isinstance(b, dict) and isinstance(b.get("tasks"), list),
                     "ledger", "board", "--all", "--json", env=env, timeout=timeout)


# rex-agents status --all reads every Rex session: 2.5-3.4 s at load 62-154, and 10 s was not enough at 136-206. A
# reader someone waits on (cos board and cos queue, deliver, cos watch) gives up after REX_STATUS_S; the
# per-minute supervisors cos serve runs in its own threads (watchdog and restart-stale --auto), whom
# no one waits on, after SUPERVISOR_S.
REX_STATUS_S, SUPERVISOR_S = 10, 60


def live_workers(env=None, timeout=None):
    """Each worker rex-agents lists in any Rex session, read within timeout seconds (REX_STATUS_S by default); None
    when that cannot be read, with why on stderr, above its caller's own failure line."""
    timeout = REX_STATUS_S if timeout is None else timeout
    try:
        done = subprocess.run(["rex-agents", "status", "--all"], capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, env=env, timeout=timeout)
    except subprocess.TimeoutExpired:
        why = f"timed out after {timeout} s"
    except OSError as exc:
        why = str(exc)
    else:
        try:
            data = json.loads(done.stdout) if done.returncode == 0 else None
        except ValueError:
            data = None
        if isinstance(data, dict) and isinstance(data.get("workers"), list):
            return [{"name": str(w.get("name")), "owner": str(w.get("owner")), "session": str(w.get("session") or ""),
                     "block": str(w.get("block") or "")} for w in data["workers"] if isinstance(w, dict)]
        why = f"exit status {done.returncode}: {' '.join(done.stderr.split())[-300:]}" if done.returncode \
            else f"printed no worker list: {done.stdout.strip()[:100]!r}"
    print(f"cos: rex-agents status --all {why}", file=sys.stderr)
    return None


def pane_records(w, env=None):
    # shortcut: calls rex directly; switch when rex-agents status prints the state.
    if not (w.get("session") and w.get("block")):
        return None
    data = read_json(lambda d: isinstance(d, dict) and isinstance(d.get("records"), list) and all(
                         isinstance(r, dict) and isinstance(r.get("state"), str)
                         and isinstance(r.get("id", ""), str)
                         and prstate.epoch(r.get("updated_at")) is not None for r in d["records"]),
                     "rex", "--autostart=false", "block", "call", "-s", w["session"], "-b", w["block"],
                     "program_status", env=env, timeout=PANE_READ_S)
    return None if data is None else data["records"]


def root(records):
    return next((r for r in records if isinstance(r, dict) and not r.get("id")), {})


def classify(records, now):
    state = root(records).get("state")
    if state == "blocked":
        return "waiting_input"
    if state == "working":
        newest = max(prstate.epoch(r["updated_at"]) for r in records)
        return "hung" if now - newest >= HUNG_S else "working"
    return {"done": "idle", "idle": "idle", "error": "error"}.get(state, "unknown")


def resume_hint(t):
    f = t.get("fields") or {}
    kind, conv = OWNER.fullmatch(f.get("owner") or "").groups()
    resume = {"codex": f"codex resume {conv}", "antigravity": f"agy --conversation {conv}"}.get(kind, f"claude --resume {conv}")
    return f"cd {shlex.quote(f['cwd']) if f.get('cwd') else '~'} && {resume}"


def open_rows(board, prs=None):
    """[task, after, wait_for, wait state] for each open task on board. after, what the task's PR waits on to merge,
    resolved here alone for every caller: its after field while that names an open task whose PR has not merged, or a
    name no task has (- among them), else None, which no task's name can be; prs, board.reads' last read of each
    task's PR, ends an after= on a task whose PR reads merged, before cos closes that task."""
    tasks = board["tasks"]
    is_open = lambda t: t.get("state") not in ("done", "dropped")
    merged = lambda t: ((prs or {}).get(t.get("id")) or {}).get("state") == "MERGED"

    def wait_state(t, seen):
        w = (t.get("fields") or {}).get("wait_for") or ""
        if not w:
            return "none"
        if t.get("state") != "blocked" or w in seen:
            return "invalid"
        d = next((x for x in tasks if x.get("id") == w), None)
        if d is None or d.get("state") == "dropped":
            return "invalid"
        if d.get("state") == "done":
            return "ready"
        return "invalid" if wait_state(d, seen + [w]) == "invalid" else "waiting"

    rows = []
    for t in filter(is_open, tasks):
        f = t.get("fields") or {}
        # Over once its task is done or dropped, or its PR reads merged.
        a = f.get("after") or None
        after = None if any(x.get("id") == a and (not is_open(x) or merged(x)) for x in tasks) else a
        rows.append([t, after, f.get("wait_for") or "-", wait_state(t, [t.get("id")])])
    return rows


def lead_panes(t, workers):
    """(the panes named for t's lead, those of them its owner's conversation runs); none for a task with no lead."""
    if not prstate.has_lead(t):
        return [], []
    h = owner_hash((t.get("fields") or {}).get("owner") or "")
    named = [w for w in workers if w["name"] == t["lead"]]
    return named, [w for w in named if h and w["owner"] == h]


def husk(w):
    """Whether the worker w's pane is a husk, a bare shell with no agent status records (Rex restores a pane so after
    a restart, still labelled with its worker); None when Rex cannot read it, or its records break Rex's schema."""
    where = ("-s", w["session"], "-b", w["block"])
    proc = read_json(lambda d: isinstance(d, dict), "rex", "--autostart=false", "block", "call", *where, "process",
                     timeout=PANE_READ_S)
    records = pane_records(w)
    if proc is None or records is None:
        return None
    name = str((proc.get("foreground") or {}).get("name") or "").lstrip("-")
    return name in leadpane.SHELLS and not records


def look(t, live):
    """(what, detail) of the task's lead among live, the workers rex-agents lists: ("live", None), ("gone", its husk
    pane or None), or ("skipped" or "failed", why)."""
    if not prstate.has_lead(t):
        return "skipped", "no lead: the chief owns it"
    if owner_hash((t.get("fields") or {}).get("owner") or "") is None:
        return "skipped", "no owner recorded"
    named, mine = lead_panes(t, live)
    if len(mine) > 1 or (named and not mine):
        return "skipped", f"a pane named {t.get('lead') or t.get('id')} belongs to another conversation"
    if not mine:
        return "gone", None
    state = husk(mine[0])
    if state is None:
        return "failed", "its pane cannot be read"
    return ("gone", mine[0]) if state else ("live", None)


def close_husk(pane, env=None):
    """Why pane, a lead's husk, is still open: '' once Rex closed it, or for no pane."""
    if not pane:
        return ""
    ok, _, err = run("rex", "--autostart=false", "block", "close", "-s", pane["session"], pane["block"], env=env)
    return "" if ok else f"closing its husk: {' '.join(err.split())}"


def resume_placed(ledger, t, argv, pane, env=None, timeout=None):
    """(resumed | live | failed, rex-agents' stderr or why) of argv, a rex-agents resume of t's lead, placed by
    leadpane in its owner's playground and run as the owner (env its base) once pane, the lead's husk if any, is
    closed: after placement, so a lead with nowhere to go keeps its husk, and never placed beside it, since rex-agents
    refuses a worker any pane is labelled with (`already has a Rex pane`). live: it failed while the lead's pane runs,
    so another resume reopened it after its caller saw it gone; a refusal over a pane that runs nothing fails."""
    owner = t["fields"]["owner"]

    def execute(placed):
        why = close_husk(pane, env)
        return (False, why) if why else run(*placed, env=as_conversation(owner, env), timeout=timeout)[::2]
    ok, err = leadpane.run(ledger, argv, execute, owner, ignore=pane["block"] if pane else None)
    if ok:
        return "resumed", err
    live = live_workers()
    return ("live" if live is not None and look(t, live)[0] == "live" else "failed"), err


def resume_lead(ledger, t, text, conv, timeout=None):
    """(resumed | failed | unknown, why) of refreshing the lead's include files, then reopening conv, the
    conversation its rex-agents record holds, in the playground as the task's owner, its husk pane closed first,
    unless refusal() objects before the refresh or after it, or its pane runs (another resume reopened it: unknown,
    so the wake is offered again and reaches it live)."""
    no = refusal(t, conv, elsewhere=False)
    if no:
        return no
    refresh_includes(t)
    # The refresh can wait minutes on the root lock: read the task again and ask again, Reason too.
    board = read_board(dict(os.environ, LEDGER_DIR=ledger))
    now = next((x for x in (board or {}).get("tasks", []) if x.get("id") == t["id"]), None)
    if now is None or now.get("state") in ("done", "dropped"):
        return ("unknown", f"{t['id']}'s ledger cannot be read") if board is None else \
            ("failed", f"{t['id']}'s task is {(now or {}).get('state') or 'gone'} now, so it is not resumed")
    no = refusal(now, conv)
    if no:
        return no
    lead = t.get("lead") or t["id"]
    live = live_workers()
    what, pane = look(now, live) if live is not None else ("failed", "rex-agents status could not be read")
    if what == "live":
        return "unknown", f"{lead} runs in a Rex pane again: another resume reopened it meanwhile"
    if what != "gone":
        return ("unknown" if what == "failed" else "failed"), f"{lead}: {pane}"
    try:
        got, err = resume_placed(ledger, now, ["rex-agents", "resume", "--name", lead, "--task", text], pane,
                                 timeout=timeout)
    except (leadpane.Error, OSError) as exc:
        return "failed", f"no place in the playground: {exc}"
    if got == "resumed":
        return "resumed", f"rex-agents resume of {lead}"
    if got == "live":
        return "unknown", f"{lead} runs in a Rex pane again: another resume reopened it meanwhile"
    err = err.strip().splitlines()[-1] if err.strip() else "no message"
    return "failed", f"rex-agents resume of {lead} failed: {err}"


READ_FAILED = object()


def git_common(path):
    """The repository path names, as its git common directory, so its checkout, a worktree of it and a folder in
    either are one; the path itself when git cannot read it."""
    ok, out, _ = run("git", "-C", path, "rev-parse", "--path-format=absolute", "--git-common-dir", timeout=10)
    return os.path.realpath(out.strip() if ok and out.strip() else path)


def branch_holder(repo, branch, ledger, task):
    """(ledger, task id) of an open task, in any ledger (another chief's included), that holds branch of repo, other
    than task in ledger; None when none does; READ_FAILED, with the ledger, when a ledger's board cannot be read."""
    unread, mine = None, git_common(repo)
    for other in ledgers()[1]:
        board = read_board(dict(os.environ, LEDGER_DIR=other))
        if board is None:
            unread = unread or other
            continue
        for t in board["tasks"]:
            f = t.get("fields") or {}
            if t.get("state") not in ("done", "dropped") and f.get("branch") == branch and f.get("repo") \
                    and (os.path.realpath(other), t.get("id")) != (os.path.realpath(ledger), task) \
                    and git_common(f["repo"]) == mine:
                return other, t["id"]
    return (READ_FAILED, unread) if unread else None


def lead_pr(t, timeout=30):
    """(url, state) of the lead's PR: its recorded pr, else the one GitHub has from its repository's branch, open or
    ended at a commit its worktree holds (the pushed head or an ancestor of HEAD; a tracking ref pruned after a merge
    and a commit made since change neither), which a lead opens before it records it; (None, "NONE") when it has
    none, its repository has no GitHub origin, or its task names no worktree and branch; state None when it cannot be
    read: a recorded pr's from pr_state, a found one's from the read of its branch's PRs that found it
    (prstate.branch_prs, newest first), so whose PR it is and its state come from one read; (None, None) when a row
    of its repository is not prstate.known (no lifecycle or no head), since that row could be its open PR."""
    f = t.get("fields") or {}
    if f.get("pr"):
        return f["pr"], pr_state(f["pr"], timeout)
    wt, branch = f.get("worktree") or "", f.get("branch") or ""
    if not (wt and branch):
        return None, "NONE"
    if not git(wt, "rev-parse", "--git-dir")[0]:
        return None, None
    repo = github_repo(wt, "origin")
    if not repo:
        return None, "NONE"
    pushed = git(wt, "rev-parse", "-q", "--verify", f"refs/remotes/origin/{branch}")[1].strip()

    head = git(wt, "rev-parse", "HEAD")[1].strip()
    default = next((r for r in ("refs/remotes/origin/HEAD", "refs/remotes/origin/main", "refs/remotes/origin/master")
                    if git(wt, "rev-parse", "-q", "--verify", r)[0]), None)

    def held(sha):
        # The pushed head or HEAD itself, else below HEAD but not already on the default branch: a branch reused from
        # main after an older PR merged with a merge commit holds that PR's head too, and it is not this lead's.
        return bool(sha) and (sha in (pushed, head) or git(wt, "merge-base", "--is-ancestor", sha, "HEAD")[0]
                              and not (default and git(wt, "merge-base", "--is-ancestor", sha, default)[0]))
    # Its repository's PRs alone (branch_prs): a fork's PR from a branch of the same name is not the lead's.
    rows = prstate.branch_prs(repo, branch, timeout)
    if rows is None or not all(prstate.known(r) for r in rows):
        return None, None
    # Nor is an older one from a reused branch.
    ours = [r for r in rows if r["state"] == "OPEN" or held(r["sha"])]
    found = next((r for r in ours if r["state"] == "OPEN"), ours[0] if ours else None)
    return (found["url"], found["state"]) if found else (None, "NONE")


def lead_conversation(t):
    """The conversation the task's lead runs, or None when its task's record is malformed or names another than its
    rex-agents record holds: a resume by name would reopen the record's."""
    f = t.get("fields") or {}
    recorded = f.get("lead_conversation")
    worker = worker_conversation(f.get("owner") or "", t.get("lead") or t.get("id") or "")
    if recorded and (not OWNER.fullmatch(recorded) or worker and worker != recorded):
        return None
    return recorded or worker


def refusal(t, conv=None, elsewhere=True, clean=True):
    """Why the lead of t must not be resumed now, as (failed | unknown, why), or None: conv is not the conversation
    its rex-agents record holds (one its task records too), it exited cleanly, it runs elsewhere on Reason (when
    elsewhere), or its PR is merged or closed; with clean false, a clean exit is no reason (a relaunch is a new
    conversation). The PR comes first, so its cos close line is always named. Every resume path asks it."""
    task, worker = t.get("id"), lead_conversation(t)
    if not worker and not conv and not (t.get("fields") or {}).get("lead_conversation"):
        return pr_refusal(t)  # no conversation known: a resume by name finds none, and says the conversation is lost
    if not worker or conv and conv != worker:
        return "failed", f"{task}'s task, rex-agents record and conversation disagree, so cos resumes none of them"
    no = pr_refusal(t)
    if no:
        return no
    if clean and end_mark(worker).exists():
        return "failed", f"{task}'s lead exited cleanly, so cos never resumes it"
    if elsewhere:
        address = conversation_address(worker)
        if address is READ_FAILED:
            return "unknown", f"Reason cannot be read, so whether {task}'s lead runs elsewhere is unknown"
        if address:
            return "failed", f"{task}'s lead runs elsewhere ({address})"
    return None


def pr_refusal(t):
    """refusal()'s PR part: (failed | unknown, why) for a merged or closed PR or one that cannot be read, else None."""
    task = t.get("id")
    url, state = lead_pr(t)
    if state is None:
        return "unknown", f"{task}'s PR state cannot be read, so it is not resumed"
    if state in ("MERGED", "CLOSED"):
        record = "" if (t.get("fields") or {}).get("pr") else f"ledger set {task} pr={url}, then "
        return "failed", f"{task}'s PR {url} is {state.lower()}: {record}cos close {task}, never resume it"
    return None


def as_reason(conv):
    env = {k: os.environ[k] for k in ("PATH", "HOME", "REASON_NETWORK_HOME") if k in os.environ}
    return as_conversation(conv, env)


def conversation_address(conv, timeout=60):
    who = read_json(lambda d: isinstance(d, dict) and isinstance(d.get("sessions"), list),
                    REASON, "who", "--json", env=as_reason(conv), timeout=timeout)
    if who is None:
        return READ_FAILED
    live = [x for x in who["sessions"] if x.get("is_me") and x.get("status") != "offline"]
    return max(reversed(live), key=lambda s: s.get("since") or 0).get("address") if live else None


def send(conv, text, current):
    """moved when current(), asked once Reason's `who` returns, whatever it returned, says conv is no longer the one to
    send to, so no send ran; else delivered when Reason took text for conv's live address; absent when its `who` lists
    no live address for conv; queued when Reason only queued it (its `queued:` receipt: the session went offline since
    `who`); unread when its `who` failed, so no send ran; unknown when the send ran and exited nonzero, so text may have
    arrived."""
    address = conversation_address(conv)
    if not current():
        return "moved"
    if address is READ_FAILED:
        return "unread"
    if not isinstance(address, str) or not address:
        return "absent"
    ok, out, _ = run(REASON, "send", address, text, timeout=60)
    return "unknown" if not ok else "queued" if "queued:" in out else "delivered"


def packet(s, ci=None):
    k = ci["round"] if ci else 0
    try:
        return prstate.packet(s, k)
    except Exception:
        return (f"WAKE {'+'.join(s['flags'])} · PR #{s['number']} @ {s['sha'][:7]}\n"
                + (prstate.round_line(k) + "\n" if k >= 2 else "")
                + 'do: run cos pr "$LEDGER_AS" and fix what it shows; push once, then end your turn.')

if __name__ == "__main__":
    if sys.argv[1:2] == ["holder"]:
        # cos start: `holder <repo> <branch> <task>` prints the task in LEDGER_DIR or another ledger that holds the
        # branch and exits 3, prints the unread ledger and exits 2, or exits 0; a crash exits 1, not 3.
        held = branch_holder(sys.argv[2], sys.argv[3], os.environ["LEDGER_DIR"], sys.argv[4])
        if held:
            print(held[1] if held[0] is READ_FAILED else f"{held[1]} in ledger {held[0]}")
        sys.exit(0 if not held else 2 if held[0] is READ_FAILED else 3)
    # cos start --recover: the task's JSON on stdin; `pr` (before the refresh and a relaunch) asks pr_refusal(),
    # `resume` refusal(), not counting a clean exit for a lead with no rex-agents record (its relaunch is a new
    # conversation). Prints why its lead must not come back and exits 1 (failed) or 2 (unknown), or exits 0.
    t = json.load(sys.stdin)
    f = t.get("fields") or {}
    lost = not worker_conversation(f.get("owner") or "", t.get("lead") or t.get("id") or "")
    got = refusal(t, clean=not lost) if sys.argv[1:] == ["resume"] else pr_refusal(t)
    if got:
        print(got[1])
    sys.exit({None: 0, "failed": 1, "unknown": 2}[got and got[0]])
