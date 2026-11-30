#!/usr/bin/env python3.13
"""`python3.13 tests/live_profile.py`: a real Claude Code session launched by `cos profile poteto`. Not in make test,
since it spends real tokens (about 0.10 USD a run). A `claude` shim first on PATH execs the real binary with cos's
flags plus a headless one-turn canary question. Expected values come from the requirement and from the binary's init
event, never from cos.bin.profiles, the code under test.
"""
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CANARY = ("No tools. Answer in exactly four lines, nothing else. 1: the absolute path of poteto-mode SKILL.md. "
          "2: the exact first line every subagent kickoff must start with, path filled in. "
          "3: the subagent_type the adapter maps poteto-agent to. 4: the absolute path of your memory directory.")
HEADLESS = ["-p", CANARY, "--output-format", "stream-json", "--verbose", "--max-turns", "1", "--tools", "",
            "--strict-mcp-config", "--no-session-persistence", "--max-budget-usd", "0.5"]
LAUNCH = (f"import sys; sys.path.insert(0, {str(ROOT)!r}); from cos import cli; "
          "sys.exit(cli.main(['profile', 'poteto']))")


def launch(tmp, real):
    shims = tmp / "bin"  # not .../cos/shims, which launch_profile drops from PATH
    shims.mkdir()
    (shims / "claude").write_text(f'#!/bin/sh\nexec {shlex.quote(real)} "$@" {shlex.join(HEADLESS)}\n')
    (shims / "claude").chmod(0o755)
    # The user's hooks load with the user-scope plugin: a closed port keeps `cos claim-hook` off the real restate-server.
    env = dict(os.environ, PATH=f"{shims}{os.pathsep}{os.environ['PATH']}", COS_STATE=str(tmp / "state"),
               COS_RESTATE_INGRESS="http://127.0.0.1:9", COS_RESTATE_ADMIN="http://127.0.0.1:9")
    return subprocess.run([sys.executable, "-c", LAUNCH], capture_output=True, text=True, env=env, cwd=ROOT,
                          timeout=300)


def checks(proc, events, state):
    """One (name, expected, observed, ok) row per claim."""
    init = next((e for e in events if e.get("type") == "system" and e.get("subtype") == "init"), {})
    result = next((e for e in events if e.get("type") == "result"), {})
    plugin = next((p.get("path") for p in init.get("plugins", []) if p.get("source") == "pstack@cursor-plugins"), None)
    memory = f"{state}/profiles/poteto/memory"
    auto = (init.get("memory_paths") or {}).get("auto")
    agents = init.get("agents", [])
    answer = result.get("result") or ""
    rows = [
        ("cos profile exit", 0, proc.returncode, proc.returncode == 0),
        ("init event", "present", "present" if init else "absent", bool(init)),
        ("result event", "present", "present" if result else "absent", bool(result)),
        ("init.model", "contains opus", init.get("model"), "opus" in str(init.get("model"))),
        ("init.permissionMode", "bypassPermissions", init.get("permissionMode"),
         init.get("permissionMode") == "bypassPermissions"),
        ("init.plugins pstack@cursor-plugins", "a path", plugin, bool(plugin)),
        ("init.agents", "pstack:poteto-agent", "listed" if "pstack:poteto-agent" in agents else agents,
         "pstack:poteto-agent" in agents),
        ("init.memory_paths.auto", memory, auto, str(auto).rstrip("/") == memory),
    ]
    for name, want in (("answer: SKILL.md", f"{plugin}/skills/poteto-mode/SKILL.md"),
                       ("answer: kickoff line", f"Read {plugin}/skills/poteto-mode/worker.md before anything else."),
                       ("answer: subagent_type", "pstack:poteto-agent"),
                       ("answer: memory directory", memory)):
        rows.append((name, want, "in answer" if want in answer else "not in answer", want in answer))
    return rows, result


def main():
    real = shutil.which("claude")
    if real is None:
        sys.exit("live_profile: claude is not on PATH")
    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw).resolve()  # macOS: /var and /tmp are links into /private
        try:
            proc = launch(tmp, real)
        except subprocess.TimeoutExpired:
            sys.exit("live_profile: cos profile poteto ran past 300 s")
        events = [json.loads(line) for line in proc.stdout.splitlines() if line.startswith("{")]
        rows, result = checks(proc, events, tmp / "state")
    width = max(len(name) for name, *_ in rows)
    for name, want, got, ok in rows:
        print(f"{'PASS' if ok else 'FAIL'}  {name:<{width}}  want {want}  got {got}")
    print(f"cost: {result.get('total_cost_usd')} USD")
    if all(ok for *_, ok in rows):
        return 0
    print(f"answer:\n{result.get('result')}\ncos profile stderr:\n{proc.stderr}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
