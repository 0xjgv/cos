import calendar
import datetime
import fcntl
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import teammate
from .bin import ingress
from .bin import profiles
from .canary import TIMEOUT_S as CANARY_TIMEOUT_S, run as canary_pass

USAGE = "usage: cos serve [--host-only]"
DOCTOR_S = 900
# The first check waits for the endpoint and the host's listeners to come up, so a restart pops up nothing.
DOCTOR_FIRST_S = 60
REVIVE_S = 60
# How long after a loop's last completed pass `cos doctor` calls cos serve hung: a minute loop's pass may resume or
# restart several sessions, and the doctor's runs 15 minutes apart.
SWEEP_DEADLINE_S, DOCTOR_DEADLINE_S = 900, 2700
# One clock for every process here that stops while the machine sleeps and restarts at boot (macOS; Linux's
# CLOCK_MONOTONIC skips suspend), so a stamp's age counts only time cos serve could run.
CLOCK = getattr(time, "CLOCK_UPTIME_RAW", time.CLOCK_MONOTONIC)
DISTILL_DAYS, DISTILL_HOUR, DISTILL_CHECK_S = (calendar.SATURDAY, calendar.SUNDAY), 10, 60
# A failed day runs again an hour after its last attempt, 3 attempts in all; `cos doctor` calls a last good run over 8
# days ago stale, since distill runs every weekend.
DISTILL_RETRY_S, DISTILL_ATTEMPTS, DISTILL_STALE_DAYS = 3600, 3, 8


def cos(*args):
    return subprocess.run([sys.executable, "-m", "cos.cli", *args], stdin=subprocess.DEVNULL).returncode


def uptime():
    return time.clock_gettime(CLOCK)


def stamp(name, deadline):
    """Record a completed pass of a loop in <state root>/.sweeps/<name>: its mtime is when, its text the deadline
    `cos doctor` holds the next pass to and `uptime()` at this one. A failed write costs the loop nothing."""
    path = profiles.state_root() / ".sweeps" / name
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{deadline} {uptime()}\n")
    except OSError as e:
        print(f"cos serve: no stamp for {name}: {e}", file=sys.stderr, flush=True)


def doctor():
    """Run `cos doctor --alert` every DOCTOR_S. It stamps before its first wait too, as `supervise` does, so the first
    run reads this process's stamps, not ones a dead one left."""
    stamp("doctor", DOCTOR_DEADLINE_S)
    time.sleep(DOCTOR_FIRST_S)
    while True:
        cos("doctor", "--alert")
        stamp("doctor", DOCTOR_DEADLINE_S)
        time.sleep(DOCTOR_S)


def machine():
    """cos/bin/machine.py, which imports its siblings from that directory."""
    bin_dir = str(Path(__file__).parent / "bin")
    if bin_dir not in sys.path:
        sys.path.append(bin_dir)
    import machine
    return machine


def supervised(key, env=os.environ):
    """Whether `cos serve` with env runs auto_revive, auto_restart, auto_watchdog, auto_failover, auto_promises,
    auto_canary or auto_merge, and why: COS_AUTO_<KEY> at 1 or 0, else machine.json's on or off, else on."""
    name = "COS_" + key.upper()
    if env.get(name) in ("0", "1"):
        return env[name] == "1", f"{name}={env[name]}"
    value = (machine().read() or {}).get(key)
    return value != "off", f"machine.json {key}" if value else "default"


def supervise(key, *args):
    """Run a cos command each minute while `supervised(key)` says on, read at each tick, so a switch needs no restart.
    Each tick stamps the command's name, on or off, and so does the start: the stamp says the loop runs."""
    stamp(args[0], SWEEP_DEADLINE_S)
    time.sleep(DOCTOR_FIRST_S)
    while True:
        if supervised(key)[0]:
            cos(*args)
        stamp(args[0], SWEEP_DEADLINE_S)
        time.sleep(REVIVE_S)


def canary():
    """Run a canary pass (cos/canary.py) every DOCTOR_S on the orchestrator while `supervised("auto_canary")` says on.
    Its stamp's deadline outlasts the wait and the longest pass with a wait to spare; a write the pass cannot make
    costs it one line."""
    deadline = 2 * DOCTOR_S + CANARY_TIMEOUT_S
    stamp("canary", deadline)
    time.sleep(DOCTOR_FIRST_S)
    while True:
        if supervised("auto_canary")[0]:
            try:
                canary_pass()
            except OSError as e:
                print(f"cos serve: canary: {e}", file=sys.stderr, flush=True)
        stamp("canary", deadline)
        time.sleep(DOCTOR_S)


def distill_due(now, last, failed):
    """Whether distill runs at now: on a weekend day from DISTILL_HOUR with no good run that day (last), and on a day
    whose runs failed (failed: its day, attempts and when the last one ended) only DISTILL_RETRY_S after the last,
    DISTILL_ATTEMPTS in all."""
    today = now.date().isoformat()
    if now.weekday() not in DISTILL_DAYS or now.hour < DISTILL_HOUR or last == today:
        return False
    return not failed or failed[0] != today or \
        (failed[1] < DISTILL_ATTEMPTS and (now - failed[2]).total_seconds() >= DISTILL_RETRY_S)


def distill_record():
    """What the distill loop recorded in the state root: the day of the last good run (.distill-ran, else ""), and
    the failed day as (day, attempts, its last attempt's end) from .distill-failed, else None."""
    root = profiles.state_root()
    try:
        last = (root / ".distill-ran").read_text().strip()
    except OSError:
        last = ""
    try:
        day, attempts = (root / ".distill-failed").read_text().split()
        failed = (day, int(attempts),
                  datetime.datetime.fromtimestamp((root / ".distill-failed").stat().st_mtime))
    except (OSError, ValueError):
        failed = None
    return last, failed


def distill():
    """Run `cos improve decisions` (the weekly agreement report and its shadow guesses), then `cos distill`, when
    `distill_due`: a good distill stamps its day in .distill-ran and clears .distill-failed, a failed one counts its
    attempts that day there, which `cos doctor` reports. The report reruns with each attempt, which changes no guess it
    recorded."""
    root = profiles.state_root()
    while True:
        last, failed = distill_record()
        now = datetime.datetime.now()
        if distill_due(now, last, failed):
            today = now.date().isoformat()
            root.mkdir(parents=True, exist_ok=True)
            cos("improve", "decisions")
            if cos("distill") == 0:
                (root / ".distill-ran").write_text(today + "\n")
                (root / ".distill-failed").unlink(missing_ok=True)
            else:
                attempts = failed[1] + 1 if failed and failed[0] == today else 1
                (root / ".distill-failed").write_text(f"{today} {attempts}\n")
        time.sleep(DISTILL_CHECK_S)


def keep(name, target):
    def run():
        try:
            why = f"exit {target()}"
        except Exception as e:
            why = f"{type(e).__name__}: {e}"
        print(f"cos serve: {name} stopped ({why})", file=sys.stderr, flush=True)
        os._exit(1)
    threading.Thread(target=run, name=name, daemon=True).start()


def main(args):
    if args not in ([], ["--host-only"]):
        print(USAGE, file=sys.stderr)
        return 2
    # One per machine, or two hosts read the same Reason sessions. The kernel drops the lock when this process dies.
    path = profiles.state_root() / "serve.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = path.open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print(f"cos serve: another cos serve holds {path}", file=sys.stderr)
        return 1
    if args:
        # A machine that was the orchestrator keeps the canary's and the merger's stamps, which no loop here renews.
        for name in ("canary", "merge-verified"):
            (profiles.state_root() / ".sweeps" / name).unlink(missing_ok=True)
    keep("host", teammate.host)
    keep("doctor", doctor)
    # On unless switched off: `cos machine --write --auto-revive off` (revive can close a pane someone just started
    # using), `--auto-restart off` (restart-stale types into agent panes), `--auto-watchdog off` (it messages leads,
    # chiefs and the human), `--auto-failover off` (it moves a capped session to another Claude account) or
    # `--auto-promises off` (it rings chiefs with their promises that fired).
    keep("revive", lambda: supervise("auto_revive", "revive", "--auto"))
    keep("restart", lambda: supervise("auto_restart", "restart-stale", "--auto"))
    keep("watchdog", lambda: supervise("auto_watchdog", "watchdog", "--auto"))
    keep("failover", lambda: supervise("auto_failover", "failover", "--auto"))
    keep("promises", lambda: supervise("auto_promises", "promises", "--auto"))
    if args:
        threading.Event().wait()
    keep("distill", distill)
    # `cos machine --write --auto-canary off` stops it: each new main or release runs `make test` for minutes.
    keep("canary", canary)
    # Orchestrator only: `cos machine --write --auto-merge off` stops it.
    keep("merge-verified", lambda: supervise("auto_merge", "merge-verified", "--auto"))
    from .durable.app import serve
    # In the main thread, where uvicorn handles SIGTERM: in-flight invocations wind down before the process exits.
    print(f"cos serve: endpoint stopped (exit {serve(ingress.PORT)})", file=sys.stderr, flush=True)
    return 1
