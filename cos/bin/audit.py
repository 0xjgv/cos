#!/usr/bin/env python3
"""cos audit: which of the named skills a lead ran, from its Claude Code transcripts on this machine.

  cos audit <task | transcript.jsonl> <skill>...
  cos audit --agent-after <epoch> <task | transcript.jsonl>

A task is read with `ledger show` from the ledger LEDGER_DIR names, and its lead's conversation names the transcript.
It reads that transcript and its <session>/subagents/*.jsonl, and prints, per skill, each signal seen and where (file:line), or `none`:
  skill  a Skill tool call naming it (<name> or <plugin>:<name>)
  read   a Read of a path ending <name>/SKILL.md, or a Bash command that names one ($P/<name>/SKILL.md too)
  agent  an Agent (or Task) call whose subagent_type is the agent the skill spawns (SPAWNS)
A signal says what the session did, not that it followed the skill: a read of SKILL.md shows it was loaded, no more.
One tool call is counted once, though a forked transcript copies its parent's. It writes nothing.

Exit 0 when every skill has a signal, 1 when one has none, 2 on bad usage or a task or transcript not found.

--agent-after prints the first fresh-context Agent (or Task) call in the main transcript, one whose subagent_type is not
fork, issued after the second <epoch> names, as `<subagent_type> <file>:<line>`; exit 1, printing `none in <transcript>`, when there is none. `cos evidence` asks it for the brief check.

Runs under the system python3 (3.9); stdlib only.
"""
import os
import re
import sys
from datetime import datetime

import actions
import effects

USAGE = "usage: cos audit <task | transcript.jsonl> <skill>...\n       cos audit --agent-after <epoch> <task | transcript.jsonl>"
SPAWNS = {"no-comments": "comment-sicko"}


def named(value, name):
    return isinstance(value, str) and (value == name or value.endswith(":" + name))


def signal(use, name, path):
    tool, inp = use.get("name"), use.get("input")
    if not isinstance(inp, dict):
        return None
    if tool == "Skill" and named(inp.get("skill"), name):
        return "skill"
    if tool == "Read" and isinstance(inp.get("file_path"), str) and path.search(inp["file_path"]) \
            or tool == "Bash" and isinstance(inp.get("command"), str) and path.search(inp["command"]):
        return "read"
    if tool in ("Agent", "Task") and name in SPAWNS and named(inp.get("subagent_type"), SPAWNS[name]):
        return "agent"
    return None


def tool_uses(files):
    """Each tool call in the transcripts as (record, tool_use, file, line), one a forked transcript copies once."""
    seen = set()
    for f in files:
        for n, r in actions.numbered(f):
            m = r.get("message")
            if r.get("type") != "assistant" or not isinstance(m, dict) or not isinstance(m.get("content"), list):
                continue
            for b in m["content"]:
                if not isinstance(b, dict) or b.get("type") != "tool_use" or b.get("id") in seen:
                    continue
                seen.add(b.get("id"))
                yield r, b, f, n


def audit(path, skills):
    found = {s: [] for s in skills}
    paths = {s: re.compile(r"(?:^|[\s/\"'=])" + re.escape(s) + r"/SKILL\.md(?![\w.-])") for s in skills}
    for _, b, f, n in tool_uses(actions.session_files(path)):
        for s in skills:
            k = signal(b, s, paths[s])
            if k:
                found[s].append((k, f, n))
    return found


def epoch(stamp):
    try:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError):
        return None


def agent_after(path, since):
    """The lead's first fresh-context Agent call issued after the second since names, as (subagent_type, file, line),
    or None. Only the main transcript counts: a subagent's own Agent calls (a review skill's reviewers) are not the
    lead's check, and one issued within since's second may predate a commit git dates to that second."""
    for r, b, f, n in tool_uses([path]):
        inp, t = b.get("input"), epoch(r.get("timestamp"))
        if b.get("name") not in ("Agent", "Task") or not isinstance(inp, dict) or t is None or t < since + 1:
            continue
        kind = inp.get("subagent_type") or "general-purpose"
        if kind != "fork":
            return kind, f, n
    return None


def transcript(target):
    if target.endswith(".jsonl"):
        return target if os.path.isfile(target) else None
    t = effects.read_json(lambda d: isinstance(d, dict) and isinstance(d.get("fields"), dict),
                          "ledger", "show", "--json", target, timeout=20)
    conv = effects.lead_conversation(t) if t else None
    return actions.transcript(conv) if conv else None


def main(argv):
    if argv[:1] == ["--agent-after"]:
        if len(argv) != 3 or not re.fullmatch(r"\d+", argv[1]):
            print(USAGE, file=sys.stderr)
            return 2
        path = transcript(argv[2])
        if path is None:
            print(f"cos audit: no Claude Code transcript found for {argv[2]}", file=sys.stderr)
            return 2
        got = agent_after(path, int(argv[1]))
        print("{} {}:{}".format(*got) if got else f"none in {path}")
        return 0 if got else 1
    if len(argv) < 2 or any(a.startswith("-") for a in argv):
        print(USAGE, file=sys.stderr)
        return 2
    path = transcript(argv[0])
    if path is None:
        print(f"cos audit: no Claude Code transcript found for {argv[0]}", file=sys.stderr)
        return 2
    found = audit(path, argv[1:])
    for s, signals in found.items():
        print(f"{s}: none" if not signals else "\n".join(f"{s}: {k} {f}:{n}" for k, f, n in signals))
    return 0 if all(found.values()) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
