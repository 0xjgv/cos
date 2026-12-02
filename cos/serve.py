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
    """Whether `cos serve` with env runs auto_revive, auto_restart, auto_watchdog or auto_failover, and why:
    COS_AUTO_<KEY> at 1 or 0, else machine.json's on or off, else on."""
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


def distill_due(now, last):
    return now.weekday() in DISTILL_DAYS and now.hour >= DISTILL_HOUR and last != now.date().isoformat()


def distill():
    stamp = profiles.state_root() / ".distill-ran"
    while True:
        try:
            last = stamp.read_text().strip()
        except OSError:
            last = ""
        now = datetime.datetime.now()
        if distill_due(now, last):
            cos("distill")
            stamp.parent.mkdir(parents=True, exist_ok=True)
            stamp.write_text(now.date().isoformat() + "\n")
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
    keep("host", teammate.host)
    keep("doctor", doctor)
    # On unless switched off: `cos machine --write --auto-revive off` (revive can close a pane someone just started
    # using), `--auto-restart off` (restart-stale types into agent panes), `--auto-watchdog off` (it messages leads,
    # chiefs and the human) or `--auto-failover off` (it moves a capped session to another Claude account).
    keep("revive", lambda: supervise("auto_revive", "revive", "--auto"))
    keep("restart", lambda: supervise("auto_restart", "restart-stale", "--auto"))
    keep("watchdog", lambda: supervise("auto_watchdog", "watchdog", "--auto"))
    keep("failover", lambda: supervise("auto_failover", "failover", "--auto"))
    if args:
        threading.Event().wait()
    keep("distill", distill)
    from .durable.app import serve
    # In the main thread, where uvicorn handles SIGTERM: in-flight invocations wind down before the process exits.
    print(f"cos serve: endpoint stopped (exit {serve(ingress.PORT)})", file=sys.stderr, flush=True)
    return 1
