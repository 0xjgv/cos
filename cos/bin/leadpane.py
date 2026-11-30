"""Open a lead's terminal, with a Rex viewer beside the parent's pane when it fits.

Herdr owns the runtime and records its terminal address in the task.
Older rex-agents leads keep their existing placement and resume behavior.

The parent is the session that ran `cos start`; its pane is the block the task records (parent_pane), while that
pane runs a program other than a bare shell. A lead joins the parent's tab while that tab fits it, and the leads
there are rebalanced after each open; else a launch opens in its own tab of the parent's session (--tab). With no
running parent pane, each lead opens in its own tab of the Rex session <ledger>-leads (--new-session). A resume
replays its launch's placement and takes neither flag, so one that does not fit the parent's tab opens beside a
shell in a new tab of <ledger>-leads, which is closed once the resume returns: the lead keeps the tab.

usage: LEDGER_DIR=<ledger> leadpane.py [--beside <block>] rex-agents <launch|resume> ...
Runs rex-agents placed so, holding the ledger's leadpane.lock through it, and exits with its status."""
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from contextlib import nullcontext
from pathlib import Path

try:
    from . import herdr, profiles
    from .identities import conversation, owner_hash, worker_record
except ImportError:
    import herdr
    import profiles
    from identities import conversation, owner_hash, worker_record

LEADS_SUFFIX = "-leads"
LEAD_PANES = 6
WORKER = "rex-agents:"
NOT_FOUND = re.compile(r'(block|session) target "[^"\n]+" not found')
SHELLS = {"zsh", "bash", "sh", "fish", "dash", "ksh", "tcsh", "csh", "nu", "login"}
HC_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")
# A resume's terminal.run waits 20 s. A staged resume Herdr still does not list after this long is abandoned:
# the next resume clears it and launches again, and reads fall back to the recorded terminal.
# shortcut: a time bound, not proof that Herdr dropped the request; replace it once Herdr can cancel a run.
RESUME_ATTEMPT_S = 600


class Error(Exception):
    pass


class MissingConversation(Error):
    pass


class ResumeEnded(Error):
    pass


def rex(*args, parse=True, stdin=None):
    try:
        done = subprocess.run(["rex", "--autostart=false", "--timeout", "8s", *args], capture_output=True, text=True,
                              timeout=10, input=stdin, stdin=None if stdin is not None else subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Error(f"rex {args[0]} failed: {exc}") from exc
    if done.returncode:
        lines = done.stderr.strip().splitlines()
        raise Error(lines[0] if lines else f"rex {args[0]} exited {done.returncode}")
    if not parse:
        return None
    try:
        return json.loads(done.stdout)
    except ValueError as exc:
        raise Error(f"rex {args[0]}: {exc}") from exc


def view(target):
    """The session holding target (a block or session id), or None when Rex has no such target."""
    try:
        return rex("session", "inspect", target, "--json")
    except Error as exc:
        if NOT_FOUND.search(str(exc)):
            return None
        raise


def window_of(found, block):
    """The window (tab) of found that holds block, or None."""
    for window in found.get("windows", []):
        if any(b.get("block_id") == block for layer in window.get("layers", []) for b in layer.get("blocks", [])):
            return window
    return None


def leaves(node):
    split = node.get("split")
    return leaves(split["before"]) + leaves(split["after"]) if split else [node["block_id"]]


def area(window, anchor):
    """The layout node right of anchor, when the tab is anchor on the left of one horizontal split and nothing
    floats; {} when anchor is alone; None for any other shape, where rex-agents would split anchor again."""
    layers = window.get("layers", [])
    if len(layers) != 1:
        return None
    root = layers[0].get("layout") or {}
    if root.get("block_id") == anchor:
        return {}
    split = root.get("split") or {}
    if split.get("direction") == "horizontal" and split.get("before", {}).get("block_id") == anchor:
        return split.get("after")
    return None


def fits(window, anchor, owner, ignore=None):
    """Whether the tab takes another of owner's panes beside anchor without shrinking it below its share.

    rex-agents grids only its caller's own workers in the area right of its driver, and splits the driver
    again for any other shape, so the tab fits while it is anchor on the left and owner's workers on the
    right, fewer than LEAD_PANES of them leads (a worker launched --with a lead does not count). ignore is a
    pane about to close, such as a husk cos revive replaces."""
    right = area(window, anchor)
    if right is None:
        return False
    mine = f"{WORKER}{owner_hash(owner)}:"
    labels = {b.get("block_id"): str(b.get("label") or "") for layer in window["layers"] for b in layer["blocks"]}
    others = [labels.get(b, "") for b in (leaves(right) if right else []) if b != ignore]
    if not all(label.startswith(mine) for label in others):
        return False
    leads = [label for label in others if not worker_record(owner, label[len(mine):]).get("beside")]
    return len(leads) < LEAD_PANES


def runs(session, block):
    """Whether Rex runs a program other than a bare shell with no agent status records in block of session."""
    got = [rex("block", "call", "-s", session, "-b", block, method) for method in ("process", "program_status")]
    if not all(isinstance(g, dict) for g in got):
        raise Error(f"rex block call {block}: not an object")
    name = str((got[0].get("foreground") or {}).get("name") or "").lstrip("-")
    return not (name in SHELLS and not got[1].get("records"))


def leads_label(ledger):
    """<ledger>-leads, within Rex's 64 characters: a long ledger name is cut and keeps a digest of itself."""
    name = Path(ledger).name
    if len(name) + len(LEADS_SUFFIX) > 64:
        name = name[:48] + "-" + hashlib.sha256(name.encode()).hexdigest()[:8]
    return name + LEADS_SUFFIX


def scratch(ledger, owner):
    """(session, block): a shell in a new tab of a <ledger>-leads session holding only owner's workers (made
    when none does), for one resume to open beside. rex-agents keeps one --new-session session per
    conversation, so several share the label; they are listed, not named."""
    label, mine = leads_label(ledger), f"{WORKER}{owner_hash(owner)}:"
    try:
        for s in rex("ls", "--json")["sessions"]:
            found = view(s["session_id"]) if s.get("label") == label else None
            if found and all(str(b.get("label") or "").startswith(mine) for w in found.get("windows", [])
                             for layer in w.get("layers", []) for b in layer.get("blocks", [])):
                return s["session_id"], rex("window", "new", "-s", s["session_id"], "--focus=false",
                                            "--json")["block_ids"][0]
        made = rex("new", label, "--json")
        return made["session_id"], made["initial_windows"][0]["block_ids"][0]
    except (LookupError, TypeError) as exc:
        raise Error(f"cannot read the tab Rex made in {label}: {exc}") from exc


def placed(ledger, command, owner=None, ignore=None, beside=None):
    """(argv, scratch block or None, parent's pane to reflow or None): command, a rex-agents launch or resume
    argv, placed for owner beside the parent's pane, block id beside or None.

    The parent's tab fits only owner's own leads. A resume whose record places it by itself (an older
    --new-session lead, --with, --group) or that has no record is left as it is."""
    owner, rec = owner or caller(), {}
    launch = command[1:2] == ["launch"]
    if not launch:
        rec = worker_record(owner, command[command.index("--name") + 1])
        if not rec or rec.get("new_session") or rec.get("group") or rec.get("beside"):
            return command, None, None
    block = beside if isinstance(beside, str) and beside.startswith("block:") else None
    found = view(block) if block else None
    window = window_of(found, block) if found else None
    if window and not runs(found["session_id"], block):
        window = None
    at = [command[0], "--session", found["session_id"], "--block", block, *command[1:]] if window else None
    if window and fits(window, block, owner, ignore):
        return at, None, block
    if launch:
        if window:
            return at + ["--tab"], None, None
        return [command[0], "launch", "--new-session", leads_label(ledger), *command[2:]], None, None
    if window and rec.get("tab"):
        return at, None, None
    session, temp = scratch(ledger, owner)
    return [command[0], "--session", session, "--block", temp, *command[1:]], temp, None


def reflow(anchor, owner):
    """Rebalance the leads right of anchor into columns of up to three, as rex-agents opens them, so an open
    after a close leaves no uneven cell. anchor's own border stays where it is. Owner's workers only."""
    found = view(anchor)
    window = window_of(found, anchor) if found else None
    right = area(window, anchor) if window else None
    if not right:
        return
    mine = f"{WORKER}{owner_hash(owner)}:"
    labels = {b["block_id"]: str(b.get("label") or "") for layer in window["layers"] for b in layer["blocks"]}
    panes = sorted(leaves(right))  # Rex block IDs are UUIDv7: launch order
    if not all(labels.get(b, "").startswith(mine) for b in panes):
        return

    def chain(parts, direction):
        return parts[0] if len(parts) == 1 else dict(direction=direction, ratio=1 / len(parts), before=parts[0],
                                                    after=chain(parts[1:], direction))

    n = len(panes)
    ncols = -(-n // 3)
    cols, start = [], 0
    for c in range(ncols):
        size = n // ncols + (c < n % ncols)
        cols.append(chain(panes[start:start + size], "vertical"))
        start += size
    target = chain(cols, "horizontal")

    def same(node, want):
        if isinstance(want, str):
            return node.get("block_id") == want
        split = node.get("split") or {}
        return (split.get("direction") == want["direction"] and abs(split.get("ratio", 0) - want["ratio"]) < 1e-6
                and same(split["before"], want["before"]) and same(split["after"], want["after"]))

    if same(right, target):
        return

    def tips(node):
        return [node] if isinstance(node, str) else tips(node["before"]) + tips(node["after"])

    def arrange(node, seed):
        if isinstance(node, str):
            return
        first = seed in tips(node["before"])
        held, other = (node["before"], node["after"]) if first else (node["after"], node["before"])
        moved = tips(other)[0]
        rex("api", "call", "session.move_block", "-", parse=False, stdin=json.dumps(dict(
            session_id=found["session_id"], block_id=moved, anchor_block_id=seed, direction=node["direction"],
            side="after" if first else "before", ratio=node["ratio"])))
        arrange(held, seed)
        arrange(other, moved)

    arrange(target, panes[0])


def lock(ledger, wait=60):
    held = open(Path(ledger) / "leadpane.lock", "a")
    for _ in range(wait * 2):
        try:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return held
        except BlockingIOError:
            time.sleep(0.5)
    held.close()
    raise Error(f"another placement has held {Path(ledger) / 'leadpane.lock'} for {wait}s")


def run(ledger, command, execute, owner=None, ignore=None, beside=None):
    """execute(argv) for command placed for owner beside its parent's pane, under the ledger's lock; then
    rebalances the parent's tab it joined, or closes the scratch tab's shell, so the resumed lead has the tab. A
    failed reflow or close costs a stderr line, never the result."""
    owner = owner or caller()
    with lock(ledger):
        argv, temp, anchor = placed(ledger, command, owner, ignore, beside)
        try:
            return execute(argv)
        finally:
            try:
                if temp:
                    rex("block", "close", "-s", temp, temp, parse=False)
                elif anchor:
                    reflow(anchor, owner)
            except (Error, LookupError, TypeError) as exc:
                print(f"leadpane: {'the shell ' + temp + ' stays open' if temp else 'no reflow'}: {exc}",
                      file=sys.stderr)


def caller():
    """The calling conversation as rex-agents names it: Codex's thread first, then Claude Code's session."""
    for key, kind in (("CODEX_THREAD_ID", "codex"), ("CLAUDE_CODE_SESSION_ID", "claude-code")):
        if os.environ.get(key):
            return f"{kind}:{os.environ[key]}"
    return ""


def ledger_call(ledger, *args):
    done = subprocess.run(["ledger", *args], env=dict(os.environ, LEDGER_DIR=str(ledger)), capture_output=True,
                          text=True, stdin=subprocess.DEVNULL, timeout=20)
    if done.returncode:
        raise Error(done.stderr.strip() or f"ledger {args[0]} failed: {done.returncode}")
    return done.stdout


def ledger_set(ledger, task, conditions, fields):
    filters = [part for key, value in conditions.items() for part in ("--if", f"{key}={value or ''}")]
    updates = [f"{key}={value or ''}" for key, value in fields.items()]
    ledger_call(ledger, "set", task["id"], *filters, *updates)


def launch_labels(ledger, task, nonce):
    ledger_key = hashlib.sha256(os.path.realpath(ledger).encode()).hexdigest()[:16]
    return {"cos.ledger": ledger_key, "cos.task": task["id"], "cos.launch": nonce}


def prompt_digest(packet):
    return hashlib.sha256(packet.encode()).hexdigest()


def resume_attempt(task):
    raw = task["fields"].get("lead_resume")
    if not raw:
        return None
    try:
        staged = json.loads(raw)
        if herdr.LAUNCH.fullmatch(staged["launch"]) and re.fullmatch(r"[0-9a-f]{64}", staged["prompt"]) \
                and type(staged.get("at", 0)) is int:
            return staged
    except (TypeError, KeyError, ValueError):
        pass
    raise Error(f"{task['id']}: invalid pending Herdr resume")


def resume_expired(task):
    """A staged resume older than RESUME_ATTEMPT_S. One staged with no time counts as old."""
    staged = resume_attempt(task)
    return bool(staged) and time.time() - staged.get("at", 0) >= RESUME_ATTEMPT_S


def resumed_terminal(ledger, task, call=None):
    """Find the local attempt by its labels, even if it exited before the reply arrived."""
    call = call or herdr.rpc
    fields, staged = task["fields"], resume_attempt(task)
    if not staged:
        return None
    labels = launch_labels(ledger, task, staged["launch"])
    labels["cos.conv"] = fields["lead_conversation"]
    rows = call("terminal.list", all=True, labels=labels).get("terminals")
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise Error(f"{task['id']}: unreadable Herdr resume inventory")
    matching = []
    for row in rows:
        address = row.get("address")
        if not isinstance(address, str):
            raise Error(f"{task['id']}: missing address in the Herdr resume inventory")
        if "/" in address:
            continue
        name = task.get("lead") or task["id"]
        actual = row.get("labels")
        if (not herdr.TERMINAL_ID.fullmatch(address) or row.get("name") != name
                or row.get("state") not in ("live", "finished")
                or not isinstance(actual, dict) or any(actual.get(k) != v for k, v in labels.items())):
            raise Error(f"{task['id']}: Herdr returned a mismatched resume terminal")
        matching.append(row)
    if len(matching) > 1:
        raise Error(f"{task['id']}: more than one terminal matches its pending resume")
    return matching[0] if matching else None


def clear_resume(ledger, task, **fields):
    saved = task["fields"]
    conditions = {key: saved.get(key) for key in ("lead_resume", "lead_launch", "lead_terminal", "lead_conversation")}
    ledger_set(ledger, task, conditions, dict(fields, lead_resume=""))


def finish_resume(ledger, task, address, beside, *, live=True):
    updates = {"lead_launch": resume_attempt(task)["launch"], "lead_terminal": address, "lead_pane": ""}
    clear_resume(ledger, task, **updates)
    updated = dict(task, fields={**task["fields"], **updates})
    return open_hc_view(ledger, updated, address, beside) if live else route_of(updated, address)


def adopt_resume(ledger, task, packet, beside, row):
    """Take over the terminal a staged resume made: row is resumed_terminal's answer for it."""
    staged = resume_attempt(task)
    if not row or (row["state"] == "live" and type(row.get("pid")) is not int):
        raise Error(f"{task['id']}: previous Herdr resume is unconfirmed; "
                    f"a resume {RESUME_ATTEMPT_S // 60} minutes after it was staged launches again")
    if row["state"] == "finished":
        finish_resume(ledger, task, row["address"], beside, live=False)
        raise ResumeEnded(f"{task['id']}: previous Herdr resume ended at {row['address']}")
    route = finish_resume(ledger, task, row["address"], beside)
    if staged["prompt"] != prompt_digest(packet):
        raise Error(f"{task['id']}: reattached a prior resume at {row['address']} which received a different prompt")
    return route


def run_rejected(exc):
    """Herdr 0.1.22 distinguishes a holder failure from a spawn that timed out."""
    message = exc.rpc_message if isinstance(exc.rpc_message, str) else ""
    if exc.kind == "spawn_failed":
        return bool(message) and message != "the holder did not answer"
    if exc.kind == "unavailable":
        return message in ("the core is stopping", "this core has used every terminal id") or message.startswith("no holder:")
    return exc.kind in ("invalid_params", "invalid_template", "config", "name_taken", "not_found",
                        "machine_unknown", "unknown_method")


def route_of(task, address):
    fields = task["fields"]
    return {"hc_machine": fields["lead_machine"], "hc_name": task.get("lead") or task["id"],
            "hc_launch": fields["lead_launch"], "hc_terminal": address, "pane": fields.get("lead_pane") or ""}


def running_hc(ledger, task, name):
    """Find this task's exact launch, including one whose recorded start lost its reply."""
    fields = task.get("fields") or {}
    machine = herdr.core_id()
    if fields.get("lead_machine") and fields["lead_machine"] != machine:
        raise Error(f"{name} belongs to a different Herdr core")
    terminals = herdr.rpc("terminal.list")["terminals"]
    for row in terminals:
        if row.get("name") != name or row.get("state") != "live":
            continue
        address = row.get("address")
        if not isinstance(address, str) or not herdr.TERMINAL_ID.fullmatch(address):
            continue
        actual = herdr.rpc("terminal.get", terminal=address)
        nonce = fields.get("lead_launch")
        labels = launch_labels(ledger, task, nonce)
        expected = fields.get("lead_terminal")
        if actual.get("name") != name or actual.get("address") != address or not nonce or \
                (expected and expected != address) or any(
                (actual.get("labels") or {}).get(k) != v for k, v in labels.items()):
            raise Error(f"a live Herdr terminal named {name} belongs to another launch")
        if actual.get("state") == "live":
            return machine, address
    return machine, None


def attach_hc(ledger, name, terminal, beside):
    hc = shutil.which("hc")
    if not hc:
        raise Error("hc is required on PATH to open a viewer")
    env = herdr.hc_env()
    command = ["/usr/bin/env", *(f"{key}={env[key]}" for key in ("HC_SESSION", "HC_SOCKET") if key in env),
               hc, "attach", terminal]
    found = view(beside) if beside and beside.startswith("block:") else None
    window = window_of(found, beside) if found else None
    opts = ["--shell=none", "--label", name, "--focus=false", "--json", "--", *command]
    if window and runs(found["session_id"], beside):
        if area(window, beside) == {}:
            return rex("split", "-b", beside, "--split=right", *opts)["block_ids"][0]
        return rex("run", "-s", found["session_id"], *opts)["block_ids"][0]
    label = leads_label(ledger)
    existing = [s for s in rex("ls", "--json")["sessions"] if s.get("label") == label]
    if len(existing) == 1:
        return rex("run", "-s", existing[0]["session_id"], *opts)["block_ids"][0]
    made = rex("new", label, "--window", name, "--shell=none", "--json", "--", *command)
    block = made["initial_windows"][0]["block_ids"][0]
    rex("block", "rename", "-s", made["session_id"], block, name, parse=False)
    return block


def named_view(name):
    sessions = rex("ls", "--json")["sessions"]
    matches = [b["block_id"] for s in sessions for w in (view(s["session_id"]) or {}).get("windows", [])
               for layer in w.get("layers", []) for b in layer.get("blocks", []) if b.get("label") == name]
    return matches[0] if len(matches) == 1 else ""


def open_hc_view(ledger, task, address, beside):
    fields = task["fields"]
    route = route_of(task, address)
    conditions = {"lead_launch": route["hc_launch"], "lead_terminal": fields.get("lead_terminal")}
    if not fields.get("lead_terminal"):
        ledger_set(ledger, task, conditions, {"lead_terminal": address})
        conditions = dict(conditions, lead_terminal=address)
    try:
        if not route["pane"] or not view(route["pane"]):
            route["pane"] = attach_hc(ledger, route["hc_name"], address, beside)
            ledger_set(ledger, task, conditions, {"lead_pane": route["pane"]})
    except (Error, OSError, LookupError, TypeError, subprocess.SubprocessError) as exc:
        print(f"leadpane: {route['hc_name']} is running in Herdr, but the Rex viewer is unavailable: {exc}",
              file=sys.stderr)
    return route


def start_hc(ledger, task, *, spec, packet, terms=None, beside=None, resume=None, locked=False):
    fields = task["fields"]
    name, worktree = task.get("lead") or task["id"], fields["worktree"]
    if not HC_NAME.fullmatch(name) or herdr.TERMINAL_ID.fullmatch(name):
        raise Error(f"Herdr lead name must be 1–32 lowercase letters, digits or hyphens and not a terminal ID: {name}")
    if task["state"] not in ("todo", "active", "review", "blocked") or not Path(worktree).is_dir():
        raise Error(f"{name}: no eligible task or worktree")
    with (nullcontext() if locked else lock(ledger)):
        if resume and resume_attempt(task):
            if fields.get("lead_machine") != herdr.core_id():
                raise Error(f"{name} belongs to a different Herdr core")
            row = resumed_terminal(ledger, task)
            if row or not resume_expired(task):
                return adopt_resume(ledger, task, packet, beside, row)
            clear_resume(ledger, task)
            fields = dict(fields, lead_resume="")
            task = dict(task, fields=fields)
        machine, address = running_hc(ledger, task, name)
        if address:
            if resume:
                raise Error(f"{name} already has a live Herdr terminal")
            return open_hc_view(ledger, task, address, beside)
        conditions = {"state": task["state"], "lead": task.get("lead"), "owner": fields.get("owner"),
                      "runner": fields.get("runner"),
                      "worktree": worktree, **{k: fields.get(k) for k in (
                          "lead_launch", "lead_terminal", "lead_conversation", "lead_resume")}}
        env = {key: os.environ[key] for key in profiles.LEAD_ENV_OVERRIDES if os.environ.get(key)}
        hc_env = herdr.hc_env()
        env.update({key: hc_env[key] for key in ("HC_SESSION", "HC_SOCKET") if key in hc_env})
        if fields.get("mode") == "codemode":
            env["CLAUDE_CODE_EXPERIMENTAL_CODE_MODE"] = "1"
        kind = spec["kind"]
        config_var = "CLAUDE_CONFIG_DIR" if kind == "claude" else "CODEX_HOME"
        if fields.get("lead_launch"):
            account = fields.get("lead_home") or ""
        else:
            account = (os.environ.get("COS_LEAD_CONFIG") if kind == "claude" else None) or os.environ.get(config_var)
            if not account:
                account = str(Path.home() / ".codex") if kind == "codex" else ""
        account = str(Path(account).expanduser().resolve()) if account else ""
        nonce = uuid.uuid4().hex
        path = os.pathsep.join(part for part in os.environ["PATH"].split(os.pathsep)
                               if not part.rstrip("/").endswith("/cos/shims"))
        env.update(LEDGER_DIR=os.path.realpath(ledger), LEDGER_AS=task["id"], COS_ROLE="lead",
                   COS_PROFILE=fields.get("profile") or "", COS_HC_NAME=name, COS_HC_MACHINE=machine,
                   COS_HC_LAUNCH=nonce, PATH=f"{profiles.PKG / 'shims'}{os.pathsep}{path}")
        if account:
            env[config_var] = account
        if resume and not resume.startswith(("claude-code:" if kind == "claude" else "codex:")):
            raise Error(f"{name}: stored conversation does not match {kind}")
        native = resume.split(":", 1)[1] if resume else str(uuid.uuid4()) if kind == "claude" else None
        conv = resume or (f"claude-code:{native}" if kind == "claude" else "")
        argv = profiles.hc_argv(spec, os.path.realpath(worktree), name, native, bool(resume), packet,
                                Path(terms).read_text() if terms else "", env)
        labels = launch_labels(ledger, task, nonce)
        if conv:
            labels["cos.conv"] = conv
        params = {"argv": argv, "name": name, "cwd": worktree, "no_parent": True, "labels": labels}
        if resume:
            staged = json.dumps({"launch": nonce, "prompt": prompt_digest(packet), "at": int(time.time())},
                                separators=(",", ":"))
            # Keep the departed terminal's binding usable until Herdr confirms its replacement.
            ledger_set(ledger, task, conditions, {"lead_resume": staged})
            task = dict(task, fields={**fields, "lead_resume": staged})
            try:
                spawned = herdr.rpc("terminal.run", timeout=20, **params)
            except herdr.HerdrError as exc:
                if run_rejected(exc):
                    clear_resume(ledger, task)
                    raise
                return adopt_resume(ledger, task, packet, beside, resumed_terminal(ledger, task))
            address = spawned.get("address")
            if not isinstance(address, str) or not herdr.TERMINAL_ID.fullmatch(address):
                return adopt_resume(ledger, task, packet, beside, resumed_terminal(ledger, task))
            return finish_resume(ledger, task, address, beside)
        new = {"runner": "hc", "lead_machine": machine, "lead_launch": nonce, "lead_terminal": "", "lead_pane": "",
               "lead_profile": fields.get("profile"), "lead_home": account, "lead_terms": terms,
               "lead_conversation": conv, "harness": spec["harness"]}
        ledger_set(ledger, task, conditions, new)
        spawned = herdr.rpc("terminal.run", **params)
        address = spawned.get("address")
        if not isinstance(address, str) or not herdr.TERMINAL_ID.fullmatch(address):
            raise Error(f"Herdr did not return a terminal address for {name}")
        updated = dict(task, fields={**fields, **new})
        return open_hc_view(ledger, updated, address, beside)


def resume_hc(ledger, task, packet, *, locked=False):
    fields = task["fields"]
    conv = fields.get("lead_conversation")
    match = conversation(conv)
    if not match:
        raise MissingConversation(f"{task['id']}: no Herdr conversation recorded")
    kind, native = match.groups()
    if not re.fullmatch(r"[a-zA-Z0-9-]+", native):
        raise Error(f"{task['id']}: invalid native conversation ID")
    default_home = ".claude" if kind == "claude-code" else ".codex"
    home = Path(fields.get("lead_home") or (Path.home() / default_home))
    if kind == "claude-code":
        transcripts = home.glob(f"projects/*/{native}.jsonl")
    else:
        transcripts = home.glob(f"sessions/**/*-{native}.jsonl")
    if not any(path.is_file() for path in transcripts):
        raise MissingConversation(f"{task['id']}: no transcript for {conv} in {home}")
    spec = profiles.resolve(fields.get("profile") or "", fields.get("harness"), fields.get("worktree"), config=home)
    return start_hc(ledger, task, spec=spec, packet=packet, terms=fields.get("lead_terms"),
                    beside=fields.get("parent_pane"), resume=conv, locked=locked)


def hc_main(args, ledger):
    command, name = args[:2]
    if command == "hc-lock":
        Path(ledger).mkdir(parents=True, exist_ok=True)
        with lock(ledger):
            return subprocess.call([name, "--hc-locked", *args[2:]])
    if command == "hc-pane":
        print(named_view(name))
        return 0
    if command == "hc-check":
        action, owner = args[2:]
        task = {"id": name, "fields": {}, **json.load(sys.stdin)}
        name = task.get("lead") or name
        if not HC_NAME.fullmatch(name) or herdr.TERMINAL_ID.fullmatch(name):
            raise Error(f"Herdr lead name must be 1–32 lowercase letters, digits or hyphens and not a terminal ID: {name}")
        if action == "recover" and resume_attempt(task):
            return 3
        # A lead name can be in use even before its task exists.
        _, address = running_hc(ledger, task, name)
        if not address:
            return 3
        if action == "recover":
            raise Error(f"{name} has a live Herdr terminal: recovery is for a lost conversation")
        if (task["fields"].get("owner") or "") != owner:
            raise Error(f"the Herdr terminal {name} belongs to another conversation")
        if action == "open":
            open_hc_view(ledger, task, address, task["fields"].get("parent_pane"))
        print(f"{name} already has a live Herdr terminal")
        return 0
    task = json.loads(ledger_call(ledger, "show", "--json", name))
    if command == "hc-resume":
        print(json.dumps(resume_hc(ledger, task, args[2], locked=True)))
        return 0
    brief, terms, beside = args[2:]
    spec = profiles.resolve(task["fields"].get("profile") or "", task["fields"].get("harness"),
                            task["fields"].get("worktree"))
    route = start_hc(ledger, task, spec=spec, packet=Path(brief).read_text(), terms=terms or None,
                     beside=beside, locked=True)
    print(json.dumps(route))
    return 0


if __name__ == "__main__":
    args = sys.argv[1:]
    if args and args[0] in ("hc-check", "hc-start", "hc-resume", "hc-lock", "hc-pane"):
        try:
            sys.exit(hc_main(args, os.environ["LEDGER_DIR"]))
        except MissingConversation as exc:
            print(f"cos-start: {exc}", file=sys.stderr)
            sys.exit(4)
        except (Error, herdr.HerdrError, profiles.Error, OSError, ValueError, LookupError, TypeError,
                subprocess.SubprocessError) as exc:
            print(f"cos-start: {exc}", file=sys.stderr)
            sys.exit(1)
    beside = args[1] if args[:1] == ["--beside"] and len(args) > 1 else None
    args = args[2:] if beside is not None else args
    if len(args) < 2 or not os.environ.get("LEDGER_DIR"):
        print("usage: LEDGER_DIR=<ledger> leadpane.py [--beside <block>] rex-agents <launch|resume> ...", file=sys.stderr)
        sys.exit(2)
    try:
        sys.exit(run(os.environ["LEDGER_DIR"], args, lambda argv: subprocess.run(argv).returncode, beside=beside))
    except (Error, OSError) as exc:
        print(f"leadpane: {exc}", file=sys.stderr)
        sys.exit(1)
