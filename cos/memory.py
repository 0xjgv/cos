"""A repo's chief memory: one folder under the state root that every chief of the repo shares, on any Claude Code
account (its autoMemoryDirectory) and any harness (Codex and agy through their prompt, as neither keeps memory per
repo)."""
import filecmp
import itertools
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from .bin.profiles import state_root


def key(url):
    """<owner>-<repo> from a remote URL (git@host:o/r.git, https://host/o/r, ssh://git@host:22/o/r.git), or None."""
    path = re.sub(r"^[A-Za-z][A-Za-z0-9+.-]*://[^/]*/|^[^/:]+:", "", url.strip()).rstrip("/").removesuffix(".git")
    parts = [re.sub(r"[^A-Za-z0-9_.-]", "", p) for p in path.split("/")[-2:]]
    return "-".join(parts) if len(parts) == 2 and all(parts) else None


def folder(root, name):
    """The repo's memory folder, made: <state root>/memory/<owner>-<repo> by root's origin remote, so each clone and
    worktree of the repo shares it; with no remote that parses, <state root>/memory/<name>, the repo's ledger name
    (cos-<repo dir>), never a harness's own (cos-<repo dir>.<harness>)."""
    try:
        url = subprocess.run(["git", "-C", root, "remote", "get-url", "origin"], capture_output=True, text=True,
                             timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        url = ""
    path = (state_root() / "memory" / (key(url) or name)).resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path


def context(folder):
    """The memory section of a Codex or agy chief's prompt, as Claude Code's own memory gives a Claude chief: the
    folder, how a memory is kept there, and MEMORY.md as it is now."""
    try:
        # Its first 200 lines, as Claude Code loads: the prompt rides Codex's argv.
        index = "\n".join((folder / "MEMORY.md").read_text(errors="replace").splitlines()[:200]).strip()
    except OSError:
        index = ""
    return "\n".join((
        "## Memory",
        "",
        f"Your memory is `{folder}`. Every chief of this repo shares it, on any account and harness.",
        "Keep one memory per file, its frontmatter first:",
        "",
        "```",
        "---",
        "name: <short-kebab-case-slug>",
        "description: <one-line summary, used to decide relevance in future conversations, so be specific>",
        "metadata:",
        "  type: <user, feedback, project or reference>",
        "---",
        "```",
        "",
        "Give each file one line in MEMORY.md, under ~150 characters, `- [Title](file.md) — one-line hook`, added by "
        "appending (`>>`), never by rewriting MEMORY.md: another chief may be adding its own. Read a memory's file when "
        "its line bears on the work.",
        "",
        f"MEMORY.md now:\n\n{index}" if index else "MEMORY.md is empty.",
    ))


def configs():
    """Claude Code's config dirs on this machine: $CLAUDE_CONFIG_DIR, then ~/.claude and each ~/.claude-<account>
    holding projects/ (not a ~/.claude.bak), each once."""
    found = [Path(os.environ["CLAUDE_CONFIG_DIR"])] if os.environ.get("CLAUDE_CONFIG_DIR") else []
    found += sorted(p for p in Path.home().glob(".claude*")
                    if re.fullmatch(r"\.claude(-[A-Za-z0-9_]+)?", p.name) and (p / "projects").is_dir())
    seen = {}
    for p in found:
        seen.setdefault(p.resolve(), p)
    return list(seen.values())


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


def main(root):
    """The main checkout of root's repo, whose path Claude Code keys the memory of each of its worktrees by; root
    itself when git does not say."""
    try:
        common = subprocess.run(["git", "-C", root, "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        common = ""
    return str(Path(common).parent) if common.endswith("/.git") else root


def migrate(root, name, dirs):
    """Fold each config dir's own memory folder for root (Claude Code's projects/<root, each character but a letter or
    digit a dash>/memory) into the repo's folder, keep it as memory.pre-cos and link its path to the folder. Prints a
    line per action and returns the exit code: 1 when a copy fails, that old folder left as it was. Nothing is deleted,
    and a second run changes nothing."""
    to = folder(root, name)
    # shortcut: Claude Code cuts a slug past 200 characters and adds a hash of the path, so such a repo's old folder is
    # not found; match its hash when a repo path that long turns up.
    slug = re.sub(r"[^A-Za-z0-9]", "-", main(root))
    changed = False
    for config in map(Path, dirs):
        old = config / "projects" / slug / "memory"
        if old.is_symlink():
            if old.resolve() != to:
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
