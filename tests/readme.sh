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
commands = set(cli.COMMANDS) | {"help"}
verbs = set(next(a for a in lcli.parser()._actions if isinstance(a, argparse._SubParsersAction)).choices)
# A command starts the span or follows a shell separator or VAR=value words, never prose ("and cos could").
START = r"(?:^(?:[A-Z_]+=\S*\s+)*|(?:&&|;|\||\$\(|\bcos)\s*)"
problems = []
for span in re.findall(r"`([^`\n]+)`", text):
    for name in re.findall(START + r"cos ([a-z][a-z-]*)", span):
        if name not in commands:
            problems.append(f"unknown command: cos {name} in `{span}`")
    for name in re.findall(START + r"ledger ([a-z][a-z-]*)", span):
        if name not in verbs:
            problems.append(f"unknown verb: ledger {name} in `{span}`")
for name in sorted(commands - {"help"}):
    if not re.search(rf"`cos {re.escape(name)}\b", text):
        problems.append(f"missing command: cos {name}")
for name in sorted(verbs):
    if not re.search(rf"ledger {re.escape(name)}\b", text):
        problems.append(f"missing verb: ledger {name}")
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
[[ $out == *"unknown command: cos frobnicate"* ]] || { echo "made-up command: $out" >&2; exit 1; }
sed 's/`cos overlap/`cos overlook/g' "$root/README.md" >"$tmp/dropped.md"
if out=$(check "$tmp/dropped.md"); then echo "a dropped command passed" >&2; exit 1; fi
[[ $out == *"missing command: cos overlap"* ]] || { echo "dropped command: $out" >&2; exit 1; }
echo ok
