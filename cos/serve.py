import fcntl
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import __commit__, __version__, teammate
from .bin import profiles

USAGE = "usage: cos serve [--host-only]"
# The loops' first tick waits for the host's listeners.
FIRST_S = 60
REVIVE_S = 60


def cos(*args):
    return subprocess.run([sys.executable, "-m", "cos.cli", *args], stdin=subprocess.DEVNULL).returncode


def machine():
    """cos/bin/machine.py, which imports its siblings from that directory."""
    bin_dir = str(Path(__file__).parent / "bin")
    if bin_dir not in sys.path:
        sys.path.append(bin_dir)
    import machine
    return machine


def supervised(key, env=os.environ):
    """Whether `cos serve` with env runs auto_restart, auto_watchdog or auto_promises, and why: COS_AUTO_<KEY> at 1 or
    0, else machine.json's on or off, else on."""
    name = "COS_" + key.upper()
    if env.get(name) in ("0", "1"):
        return env[name] == "1", f"{name}={env[name]}"
    value = (machine().read() or {}).get(key)
    return value != "off", f"machine.json {key}" if value else "default"


def supervise(key, *args):
    """Run a cos command each minute while `supervised(key)` says on, read at each tick, so a switch needs no restart;
    with key None, always (the wakes loop has no switch). The first tick starts FIRST_S after the call, and each later one
    REVIVE_S after the last one started, or as soon as it ends when it ran longer."""
    time.sleep(FIRST_S)
    while True:
        began = time.monotonic()
        if key is None or supervised(key)[0]:
            cos(*args)
        time.sleep(max(0, began + REVIVE_S - time.monotonic()))


def keep(name, target):
    def run():
        try:
            why = f"exit {target()}"
        except Exception as e:
            why = f"{type(e).__name__}: {e}"
        print(f"cos serve: {name} stopped ({why})", file=sys.stderr, flush=True)
        os._exit(1)
    threading.Thread(target=run, name=name, daemon=True).start()


def build(pid):
    """What serve.lock holds while process pid is a cos serve of this build."""
    return f"{pid} {__version__} {__commit__}\n"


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
    lock.truncate(0)
    lock.write(build(os.getpid()))
    lock.flush()
    keep("host", teammate.host)
    keep("wakes", lambda: supervise(None, "wakes"))
    # On unless switched off: `cos machine --write --auto-restart off` (restart-stale types into agent panes),
    # `--auto-watchdog off` (it subscribes leads to their PRs and rings chiefs with orphaned PR wakes) or
    # `--auto-promises off` (it rings chiefs with their promises that fired).
    keep("restart", lambda: supervise("auto_restart", "restart-stale", "--auto"))
    keep("watchdog", lambda: supervise("auto_watchdog", "watchdog", "--auto"))
    keep("promises", lambda: supervise("auto_promises", "promises", "--auto"))
    # --host-only, which an older com.0xjgv.cos passes, changes nothing.
    threading.Event().wait()
