"""A repo's chief memory: one folder under the state root that every chief of the repo shares, on any Claude Code
account (its autoMemoryDirectory). Chiefs alone write it; a lead reads it in its terms."""
import contextlib
import fcntl
import filecmp
import itertools
import json
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path, PurePosixPath
from typing import NamedTuple

from .bin.identities import same as samefile
from .bin.profiles import main_checkout, repo_memory


def folder(root):
    """The repo's memory folder (profiles.repo_memory), made."""
    path = repo_memory(root)
    path.mkdir(parents=True, exist_ok=True)
    return path


def configs():
    """The Claude Code config dirs cos knows (actions.homes(): $CLAUDE_CONFIG_DIR, COS_LEAD_CONFIG, ~/.claude and each
    ~/.claude-<account>, never a copy such as ~/.claude-work.bak) that hold projects/."""
    sys.path.insert(0, str(Path(__file__).parent / "bin"))
    import actions
    return [Path(h) for h in actions.homes() if (Path(h) / "projects").is_dir()]


def same(a, b):
    """Whether a and b hold the same: one file's bytes, or a directory's names and, under each, the same."""
    if a.is_dir() and b.is_dir():
        names = sorted(p.name for p in a.iterdir())
        return names == sorted(p.name for p in b.iterdir()) and all(same(a / n, b / n) for n in names)
    return a.is_file() and b.is_file() and filecmp.cmp(a, b, shallow=False)


def numbered(base, ext=""):
    """<base><ext>, <base>-2<ext>, <base>-3<ext> and on."""
    return (f"{base}{f'-{n}' if n > 1 else ''}{ext}" for n in itertools.count(1))


def place(src, to, label):
    """(where src belongs in to, whether it is there already): its own name, else <stem>.<label><ext>, then
    <stem>.<label>-2<ext> and on; the first that is free or holds the same."""
    stem, ext = os.path.splitext(src.name)
    for name in itertools.chain([src.name], numbered(f"{stem}.{label}", ext)):
        if not os.path.lexists(to / name):
            return to / name, False
        if same(src, to / name):
            return to / name, True


def migrate(root, dirs):
    """Fold each config dir's own memory folder for root (fold) under locked, which prune holds too, then sync (trail).
    Returns the exit code."""
    try:
        to = folder(root)
        with locked(to):
            code = fold(root, to, dirs)
            if code == 0:
                trail(to, "migrate")
            return code
    except OSError as exc:  # the folder or its lock; fold reports its own
        print(f"cos memory migrate: {exc}", file=sys.stderr)
        return 1


def fold(root, to, dirs):
    """migrate's work, under its lock: fold each config dir's own memory folder for root (Claude Code's
    projects/<root, each character but a letter or digit a dash>/memory) into the repo's folder, keep it as memory.pre-cos and link its path to the folder. Prints a
    line per action and returns the exit code: 1 when a copy fails, that old folder left as it was. Nothing is deleted,
    and a second run changes nothing."""
    # shortcut: Claude Code cuts a slug past 200 characters and adds a hash of the path, so such a repo's old folder is
    # not found; match its hash when a repo path that long turns up.
    slug = re.sub(r"[^A-Za-z0-9]", "-", main_checkout(root))
    changed = False
    for config in map(Path, dirs):
        old = config / "projects" / slug / "memory"
        if old.is_symlink():
            if old.resolve() != to and not (old.exists() and os.path.samefile(old, to)):  # to in another case
                print(f"skipped {old}: a link to {os.readlink(old)}, not {to}")
            continue
        if not old.is_dir():
            continue
        label = config.absolute().name.lstrip(".")
        renamed = {}
        try:
            for src in sorted(old.iterdir()):
                if src.name == "MEMORY.md":
                    continue
                dest, there = place(src, to, label)
                if dest.name != src.name:
                    renamed[src.name] = dest.name
                if there:
                    continue
                # Copied whole or not at all: a run cut short leaves only .<name>.partial, which the next one rewrites.
                # Put in place with link (a file) or rename (a folder), which refuse a dest a live chief wrote since.
                partial = to / f".{dest.name}.partial"
                if src.is_dir():
                    shutil.rmtree(partial, ignore_errors=True)
                    shutil.copytree(src, partial)
                    os.rename(partial, dest)
                else:
                    shutil.copy2(src, partial)
                    os.link(partial, dest)
                    partial.unlink()
                changed = True
                print(f"copied {src} to {dest}" if dest.name == src.name else
                      f"kept both: {src} differs from {to / src.name}; copied it as {dest}")
            index, mine = old / "MEMORY.md", to / "MEMORY.md"
            if index.is_file():
                text = repoint(index.read_text(), renamed)
                if not mine.exists():
                    with mine.open("x") as out:
                        out.write(text)
                    changed = True
                    print(f"copied {index} to {mine}")
                else:
                    have = mine.read_text()
                    new = missing(set(have.splitlines()), text.splitlines())
                    if new:
                        with mine.open("a") as out:
                            out.write(("\n" if have and not have.endswith("\n") else "") + "\n".join(new) + "\n")
                        changed = True
                        print(f"appended {len(new)} lines of {index} to {mine}")
            kept = next(p for p in map(old.with_name, numbered("memory.pre-cos")) if not os.path.lexists(p))
            old.rename(kept)
            print(f"moved {old} to {kept}")
            old.symlink_to(to)
            print(f"linked {old} to {to}")
            changed = True
        except (OSError, ValueError) as exc:
            print(f"cos memory migrate: {exc}", file=sys.stderr)
            return 1
    if not changed:
        print("nothing to migrate")
    return 0


def repoint(text, renamed):
    """text with each (name) of a file kept under another name (renamed: name to that name) pointing at that copy."""
    return re.sub(r"\(([^()\s]+)\)", lambda m: f"({renamed.get(m[1], m[1])})", text)


def missing(have, lines):
    """The nonblank lines not in have, once each, in order."""
    return [line for line in dict.fromkeys(lines) if line.strip() and line not in have]


@contextlib.contextmanager
def locked(to, deadline=None):
    """The flock on to's .MEMORY.md.lock that each cos write of MEMORY.md (migrate, prune, sync) holds; with a deadline
    (time.monotonic()), Failed once it passes with the lock still held elsewhere."""
    with open(to / ".MEMORY.md.lock", "a") as lock:
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | (fcntl.LOCK_NB if deadline else 0))
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise Failed(f"another cos memory command holds {to / '.MEMORY.md.lock'}") from None
                time.sleep(0.1)
        yield


def live_chiefs(root):
    """Each live chief of root's repo but the caller, as `<ledger> pid <pid>`: a chief (COS_ROLE chief) is one of
    its ledger's ($LEDGER_DIR) recorded processes, and any other caller is none; a ledger whose processes ps cannot
    read counts as live, and so does one whose chief.json cannot be read. shortcut: finds chiefs by the repo's git
    common dir (flag's repo_ledgers), so a chief in another clone of the repo, which shares its memory by origin, is
    not seen; match ledgers by repo_memory when clones share a memory folder."""
    sys.path.insert(0, str(Path(__file__).parent / "bin"))
    import flag
    from .chief import alive, recorded
    found = []
    for ledger in flag.repo_ledgers(str(root), registered=True) or []:
        rec = recorded(Path(ledger))
        procs = alive(rec) if rec else []
        if procs is None:
            found.append(f"{Path(ledger).name} pid unknown")
            continue
        if os.environ.get("COS_ROLE") == "chief" and samefile(ledger, os.environ.get("LEDGER_DIR") or ""):
            procs = procs[1:]
        found += [f"{Path(ledger).name} pid {p['pid']}" for p in procs]
    return found


def entry(line):
    """The file a MEMORY.md line indexes: the target of its first Markdown link, less `<>` and a leading ./, else None."""
    m = re.search(r"\]\(\s*(?:<([^>]+)>|([^)\s]+))", line)
    return m and re.sub(r"^\./", "", m[1] or m[2])


def prune(root, names, why):
    """Remove each fact file names (each a bare name in the repo's memory folder, or a path to one there) and each
    MEMORY.md line that indexes it (entry), under locked. The reason is posted with `ledger post` first, so a reason
    the ledger refuses (a newline, too long) changes nothing, and every removal has its record. MEMORY.md is then
    rewritten through a temp file and os.replace, its other bytes as they were, before the files go, so a cut run
    leaves at worst a fact file no line points at. Refused, with nothing changed, while another chief of the repo is
    live, since a chief appends to MEMORY.md with its own file tools, which take no lock. Returns the exit code: 1 for
    a refusal or a failure, each said on stderr."""
    try:
        to = folder(root)
        with locked(to):
            live = live_chiefs(root)
            if live:
                raise ValueError(f"another chief of this repo is live ({', '.join(live)}); prune once it exits")
            files = []
            for name in names:
                path = Path(name)
                if path.name in ("", ".", "..", "MEMORY.md", ".MEMORY.md.lock") or \
                        len(path.parts) > 1 and not samefile(path.parent, to):
                    raise ValueError(f"{name} is no fact file of {to}")
                if not stat.S_ISREG(os.lstat(to / path.name).st_mode):
                    raise ValueError(f"{name} is no plain file in {to}")
                files.append(path.name)
            files = list(dict.fromkeys(files))
            index = to / "MEMORY.md"
            text = index.read_bytes().decode() if index.exists() else ""
            posted = subprocess.run(["ledger", "post", f"memory pruned {', '.join(files)}: {why}"],
                                    capture_output=True, text=True, timeout=60)
            if posted.returncode:
                raise ValueError(f"ledger post failed, so nothing was removed: "
                                 f"{(posted.stderr or posted.stdout).strip() or f'exit {posted.returncode}'}")
            lines = re.findall(r"[^\n]*\n|[^\n]+$", text)
            kept = [line for line in lines if entry(line) not in files]
            if len(kept) != len(lines):
                tmp = to / ".MEMORY.md.tmp"
                with open(tmp, "wb") as out:
                    out.write("".join(kept).encode())
                    out.flush()
                    os.fsync(out.fileno())
                shutil.copymode(index, tmp)
                os.replace(tmp, index)
                print(f"removed {len(lines) - len(kept)} lines of {index}")
            for name in files:
                (to / name).unlink()
                print(f"removed {to / name}")
            trail(to, "prune")
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print(f"cos memory prune: {exc}", file=sys.stderr)
        return 1
    return 0


SYNC_S = 15
# cos's lines in the repo's own info files: the lock, prune's temp file and migrate's copies in flight never tracked,
# and a path both sides changed left to cos to merge.
INFO = {"exclude": [".MEMORY.md.lock", ".MEMORY.md.tmp", ".*.partial"], "attributes": ["* -merge"]}
REPO_ENV = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY",
            "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE")


class Kind(NamedTuple):
    """What a synced folder is: the verb that syncs it, named in its refusals and in cos's index lines; its .git/info
    lines (INFO's shape); and whether a copy with no MEMORY.md above it gets a line in a top-level one."""
    verb: str
    info: dict
    top: bool


CHIEF = Kind("cos memory sync", INFO, True)


class Failed(Exception):
    """A sync that did not finish, with its cause."""


def shown(text):
    """text on one line, quoted and escaped when it holds a character that does not print."""
    return text if text.isprintable() else json.dumps(text)


def reduced(name):
    """name with every character but [A-Za-z0-9_-] dropped, else remote: safe in a file name."""
    return re.sub(r"[^A-Za-z0-9_-]", "", name) or "remote"


def label():
    """This machine's name on its memory commits: its Reason name (machine.json), else its short host name."""
    sys.path.insert(0, str(Path(__file__).parent / "bin"))
    import machine
    return reduced((machine.read() or {}).get("reason") or socket.gethostname().split(".")[0])


def runner(to, name, deadline):
    """git in to, bytes out, each call bounded by deadline (time.monotonic()); Failed with git's cause on a status
    not in ok. A local call reads the repo's own .git and nothing of the human's: no system or global config, no
    default ignore or attributes file (~/.config/git/), no system attributes, and no variable but PATH, HOME, TMPDIR
    and the locale. A network call (net) keeps the human's config and environment, for its credentials and transport
    rules, less the variables that point git at another repo (REPO_ENV), with hooks and push signing off and no
    prompt."""
    local = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "TMPDIR", "LANG") or k.startswith("LC_")}
    local.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ATTR_NOSYSTEM="1", GIT_AUTHOR_NAME=name,
                 GIT_AUTHOR_EMAIL=f"{name}@cos", GIT_COMMITTER_NAME=name, GIT_COMMITTER_EMAIL=f"{name}@cos")
    remote = {k: v for k, v in os.environ.items() if k not in REPO_ENV}
    remote["GIT_TERMINAL_PROMPT"] = "0"

    def git(*args, net=False, ok=(0,), env=None):
        left = deadline - time.monotonic()
        flags = ("-c", f"core.hooksPath={os.devnull}", "-c", "push.gpgSign=false") if net else \
            ("-c", f"core.excludesFile={os.devnull}", "-c", f"core.attributesFile={os.devnull}")
        try:
            if left <= 0:
                raise subprocess.TimeoutExpired(args, 0)
            done = subprocess.run(["git", "-C", str(to), *flags, *args], capture_output=True, timeout=left,
                                  env={**(remote if net else local), **(env or {})})
        except subprocess.TimeoutExpired:
            raise Failed(f"git {args[0]} timed out: the sync is bounded at {SYNC_S} s") from None
        except OSError as exc:
            raise Failed(f"git {args[0]}: {exc}") from None
        if done.returncode not in ok:
            said = [line for line in done.stderr.decode(errors="replace").splitlines()
                    if line.strip() and not line.startswith("hint:")]
            raise Failed(f"git {args[0]} failed: {'; '.join(said) or f'exit {done.returncode}'}")
        return done
    return git


def sync(root, remote=None, if_changed=False):
    """Sync root's memory folder with its origin, under locked, within SYNC_S (synced). Returns synced's line, or
    None for a folder that does not sync; Failed with the cause."""
    deadline = time.monotonic() + SYNC_S
    try:
        to = folder(root)
        if not remote and not (to / ".git").is_dir():
            return None
        with locked(to, deadline):
            return synced(to, remote, if_changed, deadline)
    except OSError as exc:
        raise Failed(str(exc)) from None


def trail(to, what):
    """The sync at the end of migrate or prune, under the lock they hold: its line printed, and its failure a warning,
    since their own work is done and committed."""
    try:
        done = synced(to, None, False, time.monotonic() + SYNC_S)
    except (Failed, OSError) as exc:
        print(f"cos memory {what}: warning: not synced: {shown(str(exc))}; the next sync pushes it", file=sys.stderr)
    else:
        if done:
            print(done)


def synced(to, remote, if_changed, deadline, kind=CHIEF):
    """sync's work, under its lock, for a folder of kind. The folder syncs when it is a git repo with an origin;
    remote makes it one, its origin remote, and lets its history join one it does not share. Commits what changed,
    fetches, and pushes, fast-forwards or merges (merged); a merge reaches the remote before the folder changes, so a
    failure leaves the files as they were. With if_changed, a folder with nothing to commit or push stops before the
    network. Returns None for a folder that does not sync, "" when nothing moved, else a line saying what moved."""
    me = label()
    git = runner(to, me, deadline)
    dot = to / ".git"

    def origin():
        return git("config", "--get", "remote.origin.url", ok=(0, 1)).returncode == 0

    def rev(what):
        return git("rev-parse", "-q", "--verify", f"{what}^{{commit}}", ok=(0, 1)).stdout.decode().strip() or None

    def under(a, b):
        return git("merge-base", "--is-ancestor", a, b, ok=(0, 1)).returncode == 0

    def push(sha):
        git("push", "-q", "--no-verify", "origin", f"{sha}:refs/heads/main", net=True)

    if remote:
        if not dot.exists():
            git("init", "-q", "-b", "main", "--template=")
        git("remote", "set-url" if origin() else "add", "origin", remote)
    elif not dot.is_dir() or not origin():
        return None
    (dot / "info").mkdir(exist_ok=True)
    for name, lines in kind.info.items():
        have = (dot / "info" / name).read_text() if (dot / "info" / name).exists() else ""
        add = missing(set(have.splitlines()), lines)
        if add:
            with open(dot / "info" / name, "a") as out:
                out.write(("\n" if have and not have.endswith("\n") else "") + "\n".join(add) + "\n")
    git("add", "-A")
    if git("diff", "--cached", "--quiet", ok=(0, 1)).returncode:
        git("commit", "-q", "--no-verify", "-m", f"memory on {me}")
    head = rev("HEAD")
    if if_changed and head == rev("refs/remotes/origin/main"):
        return ""
    git("fetch", "-q", "--prune", "origin", "+refs/heads/*:refs/remotes/origin/*", net=True)
    theirs = rev("refs/remotes/origin/main")
    for where, c in ((to, head), ("origin", theirs)):
        for item in git("ls-tree", "-r", "-z", c).stdout.split(b"\0") if c else ():
            if item and not item.startswith((b"100644 ", b"100755 ")):  # a link or a gitlink, MEMORY.md included
                name = shown(os.fsdecode(item.partition(b"\t")[2]))
                raise Failed(f"{name} in {where} is no regular file, and a folder syncs regular files alone: it syncs "
                             "once that is gone")
    if head == theirs:
        return ""
    if head is None or theirs is not None and under(head, theirs):
        git("merge", "-q", "--ff-only", theirs)
        return f"pulled origin into {to}"
    if theirs is None or under(theirs, head):
        push(head)
        return f"pushed {to} to origin"
    base = git("merge-base", head, theirs, ok=(0, 1)).stdout.decode().strip() or None
    if base is None and not remote:
        raise Failed(f"{to} and origin share no history: `{kind.verb} --remote <url>` joins them")
    sha, kept = merged(git, head, theirs, base, me, kind)
    push(sha)
    git("merge", "-q", "--ff-only", sha)
    return "".join(f"kept both: {shown(path)} differs on {other}; its version is {shown(copy)}\n"
                   for path, (copy, other) in kept.items()) + f"merged origin into {to} and pushed it"


def merged(git, head, theirs, base, me, kind):
    """(The merge commit of head and theirs (base their merge base, None for none), made outside the folder, and
    {each path both changed: (where theirs is kept, the label)}). git
    merges a path one side changed; for one both changed, ours stays and theirs is kept beside it at the name place
    gives, labelled with the machine that pushed theirs, a modified file outlives a delete, and each MEMORY.md is
    merged by line (indexes)."""
    tree = git("-c", "merge.renames=false", "merge-tree", "--write-tree", "-z", "--no-messages",
               *(() if base else ("--allow-unrelated-histories",)), head, theirs, ok=(0, 1)).stdout
    tree, _, rest = tree.partition(b"\0")
    stages = {}
    for item in rest.split(b"\0"):
        if not item:
            break
        meta, path = item.split(b"\t", 1)
        stages.setdefault(os.fsdecode(path), {})[int(meta.split()[2])] = meta.split()[1].decode()
    other = reduced(git("log", "-1", "--format=%an", theirs).stdout.decode(errors="replace").strip())

    def blob(spec):
        return git("cat-file", "blob", spec).stdout

    names = {c: set(map(os.fsdecode, git("ls-tree", "-r", "-z", "--name-only", c).stdout.split(b"\0"))) - {""}
             for c in (base, head, theirs, tree.decode()) if c}

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp, "tree")
        work.mkdir()
        env = {"GIT_INDEX_FILE": str(Path(tmp, "index")), "GIT_WORK_TREE": str(work)}
        git("read-tree", "--reset", "-u", tree.decode(), env=env)
        renamed = {}
        for path, st in stages.items():
            if PurePosixPath(path).name == "MEMORY.md":
                continue
            (work / path).write_bytes(blob(st[2] if 2 in st else st[3]))
            if 2 in st and 3 in st:
                side = Path(tmp, "theirs", path)
                side.parent.mkdir(parents=True, exist_ok=True)
                side.write_bytes(blob(st[3]))
                copy, there = place(side, (work / path).parent, other)
                if not there:
                    os.replace(side, copy)
                renamed[path] = copy.relative_to(work).as_posix()
        sides = (base, head, theirs)
        facts = (names.get(base, set()), names[head], names[theirs], names[tree.decode()])
        for where, text in indexes(facts, lambda i, path: blob(f"{sides[i]}:{path}"), renamed, other, kind).items():
            if text or (work / where / "MEMORY.md").exists():
                (work / where).mkdir(parents=True, exist_ok=True)
                (work / where / "MEMORY.md").write_bytes(text)
        git("add", "-A", env=env)
        tree = git("write-tree", env=env).stdout.decode().strip()
    sha = git("commit-tree", tree, "-p", head, "-p", theirs, "-m", f"memory merge on {me}").stdout.decode().strip()
    return sha, {path: (copy, other) for path, copy in renamed.items()}


def indexes(facts, read, renamed, other, kind):
    """{dir: its MEMORY.md merged} for each dir where base, ours or theirs holds a MEMORY.md, the top one ("") too when
    kind.top, as a prefix ("", "alice/memory/"): facts holds the paths of base, ours, theirs and git's merge tree,
    read(i, path) gives side i's bytes of a path facts[i] holds, and renamed {each path both changed: where theirs is
    kept}. Each dir's index merges by index over the paths under it, relative to it, and a copy's cos line
    (with_copies) goes into the nearest of those dirs at or above it, none when there is none."""
    dirs = {p[:-len("MEMORY.md")] for side in facts[:3] for p in side if PurePosixPath(p).name == "MEMORY.md"}
    dirs |= {""} if kind.top else set()

    def under(paths, where):
        return {p[len(where):] for p in paths if p.startswith(where)}

    def nearest(path):
        return max((d for d in dirs if path.startswith(d)), key=len, default=None)
    merged = {}
    for where in dirs:
        texts = [read(i, where + "MEMORY.md") if where + "MEMORY.md" in facts[i] else b"" for i in range(3)]
        copies = {p[len(where):]: c[len(where):] for p, c in renamed.items() if nearest(c) == where}
        merged[where] = with_copies(index(*texts, tuple(under(f, where) for f in facts), under(renamed, where)),
                                    copies, other, kind.verb)
    return merged


def index(base, ours, theirs, facts, copied):
    """MEMORY.md merged by line from the texts, facts (the fact paths of base, ours, theirs and git's merge tree) and
    copied (the paths both sides changed) alone, rewriting no line. A line lives as long as its file: ours' lines stay
    where they were, bytes and copies, less those whose file is gone and those theirs removed while another line
    indexes their file; then theirs' new lines once, then for each file no line indexes a line of theirs that did; a
    copied path keeps ours' lines alone."""
    def lines(data):
        return re.findall(r"[^\n]*\n|[^\n]+$", data.decode(errors="surrogateescape"))

    def key(line):
        return line.rstrip("\n")
    was, tree = {key(line) for line in lines(base)}, facts[3]
    gone = set().union(*facts[:3]) - tree
    cut = was - {key(line) for line in lines(theirs)}
    mine = [line for line in lines(ours) if entry(line) not in gone]
    told = [key(line) for line in lines(theirs) if entry(line) not in gone | copied]
    new = missing({key(line) for line in mine} | was, told)
    held = {entry(line) for line in mine if key(line) not in cut} | {entry(line) for line in new}
    orphans = tree - held
    out = [line for line in mine if key(line) not in cut or entry(line) in orphans]
    indexed = held | {entry(line) for line in out}
    for line in told:
        if entry(line) in tree and entry(line) not in indexed:
            indexed.add(entry(line))
            new.append(line)
    return joined("".join(out), new)


def joined(text, new):
    """text, then each of new on a line of its own, as bytes."""
    return (text + ("\n" if text and new and not text.endswith("\n") else "") +
            "".join(line + "\n" for line in new)).encode(errors="surrogateescape")


def with_copies(text, renamed, other, verb):
    """text, MEMORY.md merged, then cos's line (copy_line) for each copy in renamed {path: copy} no line indexes."""
    text = text.decode(errors="surrogateescape")
    indexed = {entry(line) for line in text.split("\n")}
    return joined(text, [copy_line(path, copy, other, verb) for path, copy in renamed.items() if copy not in indexed])


def copy_line(path, copy, other, verb):
    """The MEMORY.md line verb writes for copy, other's version of path, which a merge kept beside it."""
    return f"- [{copy}](<{copy}>) — {other}'s version of {path}, kept beside it by {verb}"
