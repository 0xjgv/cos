import calendar
import datetime
import fcntl
import os
import subprocess
import sys
import threading
import time

from . import teammate
from .bin import ingress
from .bin import profiles

USAGE = "usage: cos serve [--host-only]"
DOCTOR_S = 900
# The first check waits for the endpoint and the host's listeners to come up, so a restart pops up nothing.
DOCTOR_FIRST_S = 60
REVIVE_S = 60
DISTILL_DAYS, DISTILL_HOUR, DISTILL_CHECK_S = (calendar.SATURDAY, calendar.SUNDAY), 10, 60


def cos(*args):
    return subprocess.run([sys.executable, "-m", "cos.cli", *args], stdin=subprocess.DEVNULL).returncode


def doctor():
    time.sleep(DOCTOR_FIRST_S)
    while True:
        cos("doctor", "--alert")
        time.sleep(DOCTOR_S)


def revive():
    time.sleep(DOCTOR_FIRST_S)
    while True:
        cos("revive", "--auto")
        time.sleep(REVIVE_S)


def restart():
    time.sleep(DOCTOR_FIRST_S)
    while True:
        cos("restart-stale", "--auto")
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
    # Off unless asked: it can close a pane someone just started using, and it reads GitHub beside the Poller.
    if os.environ.get("COS_AUTO_REVIVE") == "1":
        keep("revive", revive)
    # Off unless asked, like revive: it types into agent panes.
    if os.environ.get("COS_AUTO_RESTART") == "1":
        keep("restart", restart)
    if args:
        threading.Event().wait()
    keep("distill", distill)
    from .durable.app import serve
    # In the main thread, where uvicorn handles SIGTERM: in-flight invocations wind down before the process exits.
    print(f"cos serve: endpoint stopped (exit {serve(ingress.PORT)})", file=sys.stderr, flush=True)
    return 1
