"""A ledger task's JSON values as text, as the Bash tools read them with `jq -r '<field> // ""'` and `$(...)`, for
the Python ports of those tools (close.py, check.py).

Runs under the system python3 (3.9); stdlib only."""
import json
import re

# A lone surrogate a JSON string can spell, which jq prints as U+FFFD.
LONE = re.compile("[\ud800-\udfff]")


def raw(value):
    """value as `jq -r` prints it: null as "null", a string as is, else its JSON, indented by 2 with DEL escaped."""
    if value is None:
        return "null"
    text = value if isinstance(value, str) else json.dumps(value, indent=2, ensure_ascii=False).replace("\x7f", "\\u007f")
    return LONE.sub("�", text)


def text(value, default=""):
    """value as raw, default in its place when it is null or false; its last newlines cut, as `$(...)` cut them."""
    return (raw(default) if value is None or value is False else raw(value)).rstrip("\n")
