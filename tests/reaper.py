import os
import signal
import subprocess


def start():
    """A process whose group a test's long-lived children join (Popen's process_group=<its pid>). It blocks on a pipe
    only the test holds: when the test dies, by SIGKILL too, the kernel closes it and the reaper ends the group,
    grandchildren included (the python under uv run, cos serve's host)."""
    return subprocess.Popen(["sh", "-c", 'trap "" TERM; cat >/dev/null; kill -TERM 0; sleep 5; kill -KILL 0'],
                            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            process_group=0)


def stop(reaper):
    """Kill what is left in the group, the reaper too; the test ends its children in order first."""
    try:
        os.killpg(reaper.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    reaper.stdin.close()
    reaper.wait()
