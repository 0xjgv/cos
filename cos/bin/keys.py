"""A change's key: the one parser of a PR URL and of a change's compare key (change_ref), and the one form every reader
and writer keeps a change by (change_key).

The ledger (cos/ledger/cli.py) and when.py load this file by its path. Imports no sibling. Runs under the system
python3 (3.9); stdlib only."""
import re
from urllib.parse import unquote

# A PR URL as any reader takes one: any case, owner and repo of [\w.-], up to 20 digits (leading zeros too), and a
# trailing /, a sub-path such as /files, a ?query or a #fragment.
PR = re.compile(r"https://github\.com/([\w.-]+)/([\w.-]+)/pull/([0-9]{1,20})(/[^?#\s]*)?(?:[?#].*)?",
                re.IGNORECASE | re.ASCII)
# A PR URL exactly as GitHub writes one and no more: what a writer (ledger set pr=, ledger decide --pr) and the merge
# take, so every read and the merge name one repo.
EXACT = re.compile(r"https://github\.com/([A-Za-z0-9-]+)/([A-Za-z0-9._-]+)/pull/([1-9][0-9]{0,9})", re.ASCII)
# base and branch are git refs from a strict charset; ledger is a ledger's directory name (when.py's) and task the
# ledger's task name (cos/ledger/cli.py's NAME).
COMPARE = re.compile(r"https://github\.com/([a-z0-9_-]+)/([a-z0-9._-]+)/compare/([A-Za-z0-9._/-]+?)\.\.\."
                     r"([A-Za-z0-9._/-]+)#([A-Za-z0-9][A-Za-z0-9._-]{0,254})/([a-z0-9][a-z0-9_-]{0,62})", re.ASCII)


def ref_ok(ref):
    """Whether ref is a branch name a compare key takes, one git takes too: not HEAD, no `..`, no trailing `.`, and
    each /-separated part neither empty, nor starting with `.` or `-`, nor ending in `.lock`."""
    return ref != "HEAD" and ".." not in ref and not ref.endswith(".") and all(
        part and part[0] not in ".-" and not part.endswith(".lock") for part in ref.split("/"))


def change_ref(url, strict=False):
    """(kind, parts) of a change key, owner and repo lowercase: ("pr", (owner, repo, number)) for a PR URL as PR takes
    one, PR 0 and a . or .. path segment (%2e too, since a browser resolves it) refused, or with strict as EXACT takes
    one; ("compare", (owner, repo, base, branch, ledger, task)) for a compare key in its canonical form alone,
    https://github.com/<owner>/<repo>/compare/<base>...<branch>#<ledger>/<task>; else None, for a URL holding a
    backslash too, which a browser reads as a / and so as another path."""
    if not isinstance(url, str) or "\\" in url:
        return None
    if strict:
        m = EXACT.fullmatch(url)
        if m and m[2] not in (".", ".."):
            return "pr", (m[1].lower(), m[2].lower(), int(m[3]))
    else:
        m = PR.fullmatch(url)
        if m and int(m[3]) and not any(unquote(seg) in (".", "..") for seg in (m[1], m[2], *(m[4] or "").split("/"))):
            return "pr", (m[1].lower(), m[2].lower(), int(m[3]))
    m = COMPARE.fullmatch(url)
    if m and m[2] not in (".", "..") and ref_ok(m[3]) and ref_ok(m[4]):
        return "compare", m.groups()
    return None


def change_key(url):
    """url's change key: change_ref's parts written back, https://github.com/<owner>/<repo>/pull/<n> or the compare key
    itself; None when change_ref refuses url."""
    ref = change_ref(url)
    if not ref:
        return None
    kind, p = ref
    return f"https://github.com/{p[0]}/{p[1]}/pull/{p[2]}" if kind == "pr" else \
        f"https://github.com/{p[0]}/{p[1]}/compare/{p[2]}...{p[3]}#{p[4]}/{p[5]}"


def is_pr(url):
    """Whether change_ref reads url as a PR URL."""
    ref = change_ref(url)
    return bool(ref) and ref[0] == "pr"
