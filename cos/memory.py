"""A repo's chief memory: one folder under the state root that every chief of the repo shares, on any Claude Code
account (its autoMemoryDirectory). Chiefs alone write it; a lead reads it in its terms."""
import fcntl
import filecmp
import itertools
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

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
    """Fold each config dir's own memory folder for root (Claude Code's projects/<root, each character but a letter or
    digit a dash>/memory) into the repo's folder, keep it as memory.pre-cos and link its path to the folder. Prints a
    line per action and returns the exit code: 1 when a copy fails, that old folder left as it was. Nothing is deleted,
    and a second run changes nothing."""
    to = folder(root)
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
                # Its pointers to a file kept under another name point at that copy.
                text = re.sub(r"\(([^()\s]+)\)", lambda m: f"({renamed.get(m[1], m[1])})", index.read_text())
                if not mine.exists():
                    with mine.open("x") as out:
                        out.write(text)
                    changed = True
                    print(f"copied {index} to {mine}")
                else:
                    have = mine.read_text()
                    lines = set(have.splitlines())
                    new = [line for line in dict.fromkeys(text.splitlines()) if line.strip() and line not in lines]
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


def live_chiefs(root):
    """Each live chief of root's repo but the caller's own ($LEDGER_DIR's first), as `<ledger> pid <pid>`: a chief
    whose processes ps cannot read counts as live. shortcut: finds chiefs by the repo's git common dir (flag's
    repo_ledgers), so a chief in another clone of the repo, which shares its memory by origin, is not seen; match
    ledgers by repo_memory when clones share a memory folder."""
    sys.path.insert(0, str(Path(__file__).parent / "bin"))
    import flag
    from .chief import alive, recorded
    found = []
    for ledger in flag.repo_ledgers(str(root)) or []:
        rec = recorded(Path(ledger))
        procs = alive(rec) if rec else []
        procs = [{"pid": "unknown"}] if procs is None else procs
        if samefile(ledger, os.environ.get("LEDGER_DIR") or ""):
            procs = procs[1:]
        found += [f"{Path(ledger).name} pid {p['pid']}" for p in procs]
    return found


def prune(root, names, why):
    """Remove each fact file names (each a bare name in the repo's memory folder, or a path to one there) and every
    MEMORY.md line that links it, under the flock every `cos memory prune` takes on MEMORY.md.lock, then post the
    reason with `ledger post`. MEMORY.md is rewritten through a temp file and os.replace, before the files go, so a
    cut run leaves at worst a fact file no line points at. Refused, with nothing changed, while another chief of the
    repo is live, since a chief appends to MEMORY.md with its own file tools, which take no lock. Returns the exit
    code: 1 for a refusal or a failure, each said on stderr."""
    to = folder(root)
    try:
        with open(to / "MEMORY.md.lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            live = live_chiefs(root)
            if live:
                raise ValueError(f"another chief of this repo is live ({', '.join(live)}); prune once it exits")
            files = []
            for name in names:
                path = Path(name)
                if path.name in ("", ".", "..", "MEMORY.md", "MEMORY.md.lock") or \
                        len(path.parts) > 1 and not samefile(path.parent, to):
                    raise ValueError(f"{name} is no fact file of {to}")
                if not stat.S_ISREG(os.lstat(to / path.name).st_mode):
                    raise ValueError(f"{name} is no plain file in {to}")
                files.append(path.name)
            index, linked = to / "MEMORY.md", re.compile(r"\]\((?:\./)?(" + "|".join(map(re.escape, files)) + r")\)")
            lines = index.read_text().splitlines(keepends=True) if index.exists() else []
            kept = [line for line in lines if not linked.search(line)]
            if len(kept) != len(lines):
                tmp = to / ".MEMORY.md.tmp"
                with open(tmp, "w") as out:
                    out.write("".join(kept))
                    out.flush()
                    os.fsync(out.fileno())
                shutil.copymode(index, tmp)
                os.replace(tmp, index)
            for name in files:
                (to / name).unlink()
                print(f"removed {to / name}")
            print(f"removed {len(lines) - len(kept)} lines of {index}")
    except (OSError, ValueError) as exc:
        print(f"cos memory prune: {exc}", file=sys.stderr)
        return 1
    try:
        posted = subprocess.run(["ledger", "post", f"memory pruned {', '.join(files)}: {why}"], capture_output=True,
                                text=True, timeout=60)
        failed = ((posted.stderr or posted.stdout).strip() or f"exit {posted.returncode}") if posted.returncode else ""
    except (OSError, subprocess.TimeoutExpired) as exc:
        failed = str(exc)
    if failed:
        print(f"cos memory prune: removed, but ledger post failed: {failed}", file=sys.stderr)
        return 1
    return 0
