#!/usr/bin/env bash
# README.md names only commands and ledger verbs the CLI has, and names every one it has.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)

check() {
  python3.13 - "$root" "$1" <<'EOF'
import argparse, re, sys
sys.path.insert(0, sys.argv[1])
from cos import cli
from cos.ledger import cli as lcli

text = open(sys.argv[2]).read()
EXTRA = {"help", "-h", "--help", "--version"}  # what cos/cli.py main takes beside COMMANDS
commands = set(cli.COMMANDS) | EXTRA
verbs = set(next(a for a in lcli.parser()._actions if isinstance(a, argparse._SubParsersAction)).choices) | {"_hook", "-h", "--help"}
# Code: each inline span and each line of a fenced block.
code = re.findall(r"`([^`\n]+)`", re.sub(r"^```.*?^```", "", text, flags=re.S | re.M))
code += [line for block in re.findall(r"^```[^\n]*\n(.*?)^```", text, re.S | re.M) for line in block.split("\n")]
# A command starts the code or a shell separator, after any VAR=value words, never prose ("and cos could").
# shortcut: quotes are not parsed, so a `; cos x` inside a quoted argument counts as a command.
START = r"(?:^\s*|(?:&&|;|\||\$\(|\bcos)\s*)(?:[A-Z_]+=\S*\s+)*"
problems, seen = [], set()
for span in code:
    for tool, names in (("cos", commands), ("ledger", verbs)):
        for name in re.findall(START + tool + r" ([^\s;|&)\\`<]+)", span):
            name = name.removesuffix(":")  # the whole word, less the colon that ends a message's prefix
            seen.add((tool, name))
            if name not in names:
                problems.append(f"unknown: {tool} {name} in `{span}`")
problems += [f"missing: cos {n}" for n in sorted(commands - EXTRA) if ("cos", n) not in seen]
problems += [f"missing: ledger {n}" for n in sorted(verbs - {"-h", "--help"}) if ("ledger", n) not in seen]
print("\n".join(problems))
sys.exit(1 if problems else 0)
EOF
}

out=$(check "$root/README.md") || { echo "README.md: $out" >&2; exit 1; }

# The check fails on a made-up command and on a command the README drops.
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
{ cat "$root/README.md"; echo 'Run `cos frobnicate` daily.'; } >"$tmp/made-up.md"
if out=$(check "$tmp/made-up.md"); then echo "a made-up command passed" >&2; exit 1; fi
[[ $out == *"unknown: cos frobnicate"* ]] || { echo "made-up command: $out" >&2; exit 1; }
# Rename every mention of one command, whichever the CLI lists first, away.
cmd=$(python3.13 -c 'import sys; sys.path.insert(0, sys.argv[1]); from cos import cli; print(sorted(cli.COMMANDS)[0])' "$root")
python3.13 -c 'import re, sys; print(re.sub(r"\bcos " + sys.argv[2] + r"\b", "cos zz-" + sys.argv[2], open(sys.argv[1]).read()), end="")' \
  "$root/README.md" "$cmd" >"$tmp/dropped.md"
if out=$(check "$tmp/dropped.md"); then echo "a dropped command passed" >&2; exit 1; fi
[[ $out == *"missing: cos $cmd"* ]] || { echo "dropped command: $out" >&2; exit 1; }
echo ok
