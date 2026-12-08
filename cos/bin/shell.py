"""What the Bash tools got from the shell, for their Python ports (close.py, check.py): a ledger task's JSON values
read as `jq -r '<field> // ""'` and `$(...)` read them, lines written as echo wrote them, and commands started as the
shell started them.

Runs under the system python3 (3.9); stdlib only."""
import functools
import json
import os
import re
import subprocess
import sys

# A lone surrogate a JSON string can spell, which jq prints as U+FFFD.
LONE = re.compile("[\ud800-\udfff]")

# Commands start as the shell started them: with the fds it was given and the signals it was told to ignore.
run = functools.partial(subprocess.run, close_fds=False, restore_signals=False)
Popen = functools.partial(subprocess.Popen, close_fds=False, restore_signals=False)


def raw(value):
    """value as `jq -r` prints it: null as "null", a string as is, else its JSON, indented by 2 with DEL escaped."""
    if value is None:
        return "null"
    text = value if isinstance(value, str) else json.dumps(value, indent=2, ensure_ascii=False).replace("\x7f", "\\u007f")
    return LONE.sub("�", text)


def text(value, default=""):
    """value as raw, default in its place when it is null or false; its last newlines cut, as `$(...)` cut them."""
    return (raw(default) if value is None or value is False else raw(value)).rstrip("\n")


def write(fd, line):
    """Write all of line, UTF-8, to fd unbuffered, as echo wrote it, so nothing is left to fail at exit; whether it
    went, as echo's status says. A write error (a reader gone, a closed fd) is said on stderr: the tools run with
    SIGPIPE ignored, as cli.py passes it on, so the shell's echo failed and went on."""
    if fd == 2 and sys.stderr is None:  # fd 2 closed at launch, so it may now be a file of ours
        return False
    data = line.encode("utf-8", "surrogateescape")
    try:
        while data:
            data = data[os.write(fd, data):]
    except OSError as exc:
        if fd != 2:
            write(2, f"{exc}\n")
        return False
    return True
