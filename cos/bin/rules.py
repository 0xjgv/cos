"""The rules the human sets on the fly (`cos set`, `cos rules`): the one reader and writer of their doc, wakes.db's ROW,
{scope: {key: {"value", "expires" (UTC, or None), "by" (the conversation that set it, or "shell"), "at"}}}.

A scope is "*", "owner/*", "owner/repo" or "owner/repo#N", in lower case; for one PR and one key the narrowest scope
that holds a rule not expired wins. wakes.py and cos/cli.py read and write the row itself through wakes.db's one
reader; nothing here opens a file. Runs under the system python3 (3.9); stdlib only."""
import json
import re

try:
    from . import keys, prstate  # as cos.bin.rules: its siblings, never a top-level keys module loaded earlier
except ImportError:
    import keys
    import prstate

ROW = ("Rules", "rules")
UNITS = {"m": 60, "h": 3600, "d": 86400}


def note(value):
    return None if value.strip() and value.isprintable() else "a note is one line of printable text"


def kinds(value):
    bad = [k for k in value.split(",") if k[:1] != "-" or k[1:] not in prstate.FLAGS]
    return f"{bad[0]!r} is none of {', '.join('-' + f for f in prstate.FLAGS)}" if bad else None


def pause(value):
    return None if value in ("on", "off") else f"{value!r} is neither on nor off"


def bots(value):
    bad = [b for b in value.split(",") if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,38}", b)]
    return f"{bad[0]!r} is no GitHub login" if bad else None


KEYS = {"note": note, "kinds": kinds, "pause": pause, "bots": bots}  # each key's check of a value: why it refuses it, or None


def scope_of(text):
    """The scope text names, a PR's URL included; ValueError for none. Each owner, repo and number passes the one PR
    parser, keys.change_ref."""
    if text == "*":
        return text
    m = re.fullmatch(r"([^/#]+)/(?:(\*)|([^/#]+?)(#[0-9]+)?)", text)
    ref = keys.change_ref(f"https://github.com/{m[1]}/{m[3] or 'x'}/pull/{(m[4] or '#1')[1:]}" if m else text)
    if not ref or ref[0] != "pr":
        raise ValueError(f"{text!r} is no scope: *, owner/*, owner/repo, owner/repo#N or a PR's URL")
    owner, repo, n = ref[1]
    return f"{owner}/*" if m and m[2] else f"{owner}/{repo}" if m and not m[4] else f"{owner}/{repo}#{n}"


def parse(args):
    """(scope, key, value, seconds) of `cos set`'s args, value "" to remove the rule and seconds None for no expiry;
    ValueError says what is wrong. Only --for is an option: every other word after the key is the value."""
    words, seconds = list(args), None
    if "--for" in words:
        i = words.index("--for")
        m = re.fullmatch(r"0*([1-9][0-9]{0,4})([mhd])", "".join(words[i + 1:i + 2]), re.ASCII)
        if not m:
            raise ValueError("--for takes a number from 1 to 99999 and m, h or d, such as 2h")
        seconds = int(m[1]) * UNITS[m[2]]
        del words[i:i + 2]
    if len(words) < 2 or "--for" in words:
        raise ValueError("it takes a scope, a key and at most one --for")
    scope, key, value = scope_of(words[0]), words[1], " ".join(words[2:])
    if key not in KEYS:
        raise ValueError(f"{key!r} is no key: {' or '.join(KEYS)}")
    why = KEYS[key](value) if len(words) > 2 else seconds and "--for needs a value"
    if why:
        raise ValueError(why)
    return scope, key, value, seconds


def live(rule, now):
    return not rule["expires"] or prstate.epoch(rule["expires"]) > now


def put(doc, scope, key, rule, now):
    """rule set in doc at scope and key, None removing the one there, with every expired rule dropped. Whether a live
    rule was there."""
    old = (doc.get(scope) or {}).get(key)
    rows = {**doc, scope: {**(doc.get(scope) or {}), key: rule}}
    doc.clear()
    for at, held in rows.items():
        kept = {k: r for k, r in held.items() if r and live(r, now)}
        if kept:
            doc[at] = kept
    return bool(old) and live(old, now)


def holds(doc, url, now):
    """{key: (scope, rule)} for the PR url, each key's narrowest rule not expired; {} for a key that is no PR's."""
    kind, ref = keys.change_ref(url) or ("", ())
    found = {}
    if kind == "pr":
        owner, repo, n = ref
        for scope in ("*", f"{owner}/*", f"{owner}/{repo}", f"{owner}/{repo}#{n}"):
            found.update({k: (scope, r) for k, r in (doc.get(scope) or {}).items() if live(r, now)})
    return found


def dropped(doc, url, now):
    """The kinds (prstate.FLAGS) that wake nobody for the PR url."""
    held = holds(doc, url, now).get("kinds")
    return {k[1:] for k in held[1]["value"].split(",")} if held else set()


def paused(doc, url, now):
    """Whether cos originates nothing about the PR url: its pause rule is on."""
    held = holds(doc, url, now).get("pause")
    return bool(held) and held[1]["value"] == "on"


def named(doc, url, now):
    """The logins, in lower case, that count as bots for the PR url beside the accounts GitHub types so."""
    held = holds(doc, url, now).get("bots")
    return set(held[1]["value"].lower().split(",")) if held else set()


def note_line(doc, url, now):
    """The line a wake of the PR url carries for its note, or ""."""
    held = holds(doc, url, now).get("note")
    return f"note: {shown(held[1]['value'])}" if held else ""


def shown(text):
    """text on one line, escaped when it holds a character not printable."""
    return text if text.isprintable() else json.dumps(text)


def listed(doc, url, now):
    """The lines `cos rules` prints: each rule of doc not expired, or for a PR's url the rule that holds for each key."""
    def line(head, rule, came=""):
        ends = f"until {rule['expires']}" if rule["expires"] else "no expiry"
        return shown(f"{head}: {rule['value']} ({came}{ends}; set {rule['at']} by {rule['by']})")
    if url:
        held = holds(doc, url, now)
        return [line(k, held[k][1], f"from {held[k][0]}; ") if k in held else f"{k}: no rule" for k in KEYS]
    return [line(f"{scope} {k}", r) for scope, rows in sorted(doc.items()) for k, r in sorted(rows.items())
            if live(r, now)] or ["no rules"]
