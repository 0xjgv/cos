#!/usr/bin/env python3
"""cos audit: which of the named skills a lead ran, from its Claude Code transcripts on this machine.

  cos audit <task | transcript.jsonl> <skill>...

A task is read with `ledger show` from the ledger LEDGER_DIR names; its lead's conversation (lead_conversation, else
its rex-agents record) names the transcript, found under each config home cos knows. It reads that transcript and its
<session>/subagents/*.jsonl, and prints, per skill, each signal seen and where (file:line), or `none`:
  skill  a Skill tool call naming it (<name> or <plugin>:<name>)
  read   a Read of a path ending skills/<name>/SKILL.md, or a Bash command that names one
  agent  an Agent (or Task) call whose subagent_type is the agent the skill spawns (SPAWNS)
A signal says what the session did, not that it followed the skill: a read of SKILL.md shows it was loaded, no more.
One tool call is counted once, though a forked transcript copies its parent's. It writes nothing.

Exit 0 when every skill has a signal, 1 when one has none, 2 on bad usage or a task or transcript not found.

Runs under the system python3 (3.9); stdlib only.
"""
import os
import re
import sys

import actions
import effects

USAGE = "usage: cos audit <task | transcript.jsonl> <skill>..."
# The agent a skill must spawn, when the skill is not run with the Skill tool.
SPAWNS = {"no-comments": "comment-sicko"}


def named(value, name):
    return isinstance(value, str) and (value == name or value.endswith(":" + name))


def kind(use, name, path):
    """The signal a tool_use block gives for `name`, whose SKILL.md `path` matches, or None."""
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


def audit(path, skills):
    """{skill: [(signal, file, line)]} over the session's files, each tool call once by its id."""
    seen, found = set(), {s: [] for s in skills}
    paths = {s: re.compile(r"(?:^|[\s/\"'=])skills/" + re.escape(s) + r"/SKILL\.md(?![\w.-])") for s in skills}
    for f in actions.session(path):
        for n, r in actions.numbered(f):
            m = r.get("message")
            if r.get("type") != "assistant" or not isinstance(m, dict) or not isinstance(m.get("content"), list):
                continue
            for b in m["content"]:
                if not isinstance(b, dict) or b.get("type") != "tool_use" or b.get("id") in seen:
                    continue
                seen.add(b.get("id"))
                for s in skills:
                    k = kind(b, s, paths[s])
                    if k:
                        found[s].append((k, f, n))
    return found


def transcript(target):
    if target.endswith(".jsonl"):
        return target if os.path.isfile(target) else None
    t = effects.read_json(lambda d: isinstance(d, dict) and isinstance(d.get("fields"), dict),
                          "ledger", "show", "--json", target, timeout=20)
    conv = effects.lead_conversation(t) if t else None
    return actions.transcript(conv) if conv else None


def main(argv):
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
