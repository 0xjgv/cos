# Lead-contract conformance: Claude Code, Codex, agy

Which harness can run a `cos` lead, and with what gaps.
Measured 2026-12-02 on the laptop (juans-gaitan-0xjgv-mini): claude 2.1.334, codex-cli 0.173.0, agy 1.5.22, rex-agents f550718, cos HEAD a4cfa8b.
Each cell is `pass`, `fail` or `gap` (a gap with a known fix), a one-line reason, and its capture under `harness-conformance/`.
Line numbers are at a4cfa8b: another session edited `cos/bin/cos-start`, `cos/bin/profiles.py` and the profiles while these probes ran.
`cos revive --auto` was removed after these measurements, so its results in row 7 and fix 7 are historical; `probes/resume.sh` now checks the hand-run `cos revive` and the PR-wake resume instead.
Every probe is a script in `harness-conformance/probes/`; `env.sh` gives it a scratch ledger and state root, Restate at a closed port and no `REASON_NETWORK`.

## Table

| Lead duty | Claude Code | Codex | agy |
|---|---|---|---|
| 1. Launch (`cos start` → `rex-agents launch`) | **pass**: dry run builds `rex-agents launch --model claude-opus-5-5 --permission-mode bypassPermissions --append-system-prompt-file … --settings <guard>`; 126 real leads ran. `launch.txt`, `history.txt` | **pass**: dry run builds `--model gpt-6.2-sol --effort high` with `--config hooks.<5 events>`; the poteto-sol profile resolves here. No Codex lead has run on a real ledger. `launch.txt`, `history.txt` | **fail**: `profiles.py` refuses `unknown harness 'agy'`; `rex-agents launch --model gemini-3-pro` refuses `Unknown model family gemini-3-pro: expected claude-* or gpt-*`. `launch.txt` |
| 2. Terms reach the system/developer prompt | **pass**: rex-agents turns the file into `--append-system-prompt=`; the contract's terms case passes. `terms.txt` | **pass**: `-c developer_instructions=…`; live canary `MARMALADE-17` came back. `codex-exec.txt`, `terms.txt` | **gap**: no lead path picks the agy preface or writes an agent. A custom agent in an `--add-dir` folder does deliver terms: live canary `TANGERINE-42` came back. `agy-print.txt` |
| 3. Claim hook (push subscribes, merge denied, Stop refused when a wake is owed) | **pass**: contract hook cases pass on Claude payloads; the lead gets the guard in `--settings`, and push/`SessionStart`/`SessionEnd` from the user's settings. Those settings have no `Stop` hook on this laptop. `claim-hook.txt` | **pass**: contract cases pass on Codex payloads; `cos start` passes `SessionStart PreToolUse PostToolUse Stop SessionEnd`; a live exec fired all five. `claim-hook.txt`, `codex-exec.txt` | **gap**: hook logic passes on agy payloads (`decision: deny`, Stop `continue`, push subscribes `antigravity:<id>`), and a live `-p` turn fired a plugin's `SessionStart PreInvocation PreToolUse PostToolUse Stop`. Nothing wires them for a lead. agy sends no `SessionEnd`. `claim-hook.txt`, `agy-print.txt` |
| 4. WAKE handling | **pass** (history): `deliver.py` sends the packet with `reason-network send`; Reason's MCP server reaches the session busy or idle. `wake.txt`, `history.txt` | **pass** (inferred): Reason hooks run on `PostToolUse`, `Stop` and `UserPromptSubmit` (mail between tool calls); the README says Reason pushes to an idle Codex session. Not measured end to end. `wake.txt` | **gap**: Reason hooks run on `PreInvocation` (every model call: invocations 0 and 1 in one turn) and `PostToolUse`, so a busy lead gets mail. An idle lead gets none until its next turn: the doorbell is chief-only. `wake.txt`, `agy-print.txt` |
| 5. Reason `DONE:`/`FAILED:`/`QUESTION:` | **pass**: `claude mcp list` shows `reason-network … ✔ Connected`. `reason-mcp.txt` | **pass**: `codex mcp list` lists `reason-network`; rex-agents relays its `mcp__reason_network__ask_user`. Nothing was sent. `reason-mcp.txt` | **pass** (inferred): `agy mcp list` shows `reason-network stdio enabled`; Reason registered the live `-p` session and told it "list_team and send_message reach them". This depends on the user's `~/.gemini` config. Nothing was sent. `reason-mcp.txt`, `agy-print.txt` |
| 6. `cos evidence` brief check (transcript read) | **pass**: `cos audit --agent-after` finds the Agent call; `actions.transcript` resolves `claude-code:<id>` to `~/.claude/projects/…/<id>.jsonl`. `evidence.txt` | **gap**: `actions.transcript("codex:<id>")` is `None`, so `cos evidence` passes with `unverified: brief check: no Claude Code transcript`. On a real rollout, `audit` prints `none` although the rollout holds a `spawn_agent` call. `evidence.txt` | **gap**: same `None` lookup, and the same `unverified` line. `transcript_full.jsonl` holds `PLANNER_RESPONSE` steps with `tool_calls`. agy's subagent tool is not measured. `evidence.txt` |
| 7. Restart / revive (`restart.py`, `revive.py`, `cos start --recover`) | **pass**: (historical) `revive --auto` tracked Claude sessions (test passed); `restart-stale` reads Claude's registry; `--recover` relaunches as `claude:<model>`. `resume.txt` | **gap**: `cos revive` by hand and `--recover` work through rex-agents' record (`codex` kind accepted; `gpt-*` relaunches as `codex:`). (Historical: `revive --auto` skipped Codex, since `tracked()` was Claude-only.) `restart-stale` does not apply (it upgrades Claude Code binaries). `resume.txt` | **fail**: `identities.record_conversation` drops `antigravity` and `agy` records. No `SessionEnd` means no clean-exit mark. There is no rex-agents record to resume. `resume.txt` |
| 8. Resume (`rex-agents resume`, `leadpane.py`) | **pass**: `claude --resume <id>` from the record; `leadpane` places it whatever the harness. `resume.txt` | **pass**: `codex resume … -- <id> <task>` (rex-agents `core.py:778,810`); the deliver test closes a Codex-recorded lead. No live Codex resume ran. `resume.txt` | **fail**: `deliver.resume` → `no resume here for a antigravity session with no rex-agents record`. `resume.txt` |
| 9. Account | **pass**: `COS_LEAD_CONFIG` becomes the lead's `CLAUDE_CONFIG_DIR`; without it rex-agents passes on the driver's. `account.txt` | **gap**: `CODEX_HOME` reaches the lead only when it is set in `cos start`'s own environment. There is no lead-only setting like `COS_LEAD_CONFIG`. `account.txt` | **gap** (unsettled): `agy --help` names no config-dir or account setting (`--project` picks a project); the account is the user's agy login under `~/.gemini`. Inferred, not measured. `account.txt`, `agy-cli.txt` |

Row 1 quotes the agy refusal measured at a4cfa8b; at this PR's head `profiles.py` refuses `--harness agy:…` with `cos launches agy only as a chief: rex-agents cannot launch, resume or revive an agy session (it takes only claude-* and gpt-* models); the cos repo's docs/experiments/harness-conformance.md has the probes`.

## Lead harness verdict

- **Claude Code: can lead.** 126 real-ledger leads, 88 closed (82 done, 6 dropped); the cos cost median is 2,471,871 units per merged PR (`history.txt`).
- **Codex: can lead, with listed workarounds.** Run `LEDGER_DIR=<ledger> cos revive` by hand for a dead Codex lead, as for any lead (row 7).
  The chief reads the rollout for the brief check, since `cos evidence` says `unverified` (row 6).
  Export `CODEX_HOME` before `cos start` to choose the account (row 9).
  It is unproven on a real ledger: no Codex lead and no poteto-sol task has ever run (`history.txt`).
  A Codex lead also inherits sandbox and approvals from `~/.codex/config.toml` (here `danger-full-access`), because rex-agents passes no bypass flag (inferred risk on a machine with the default sandbox).
- **agy: cannot lead.** It fails Launch (1), Restart/revive (7) and Resume (8), and has gaps in Terms (2), Claim-hook wiring (3), idle WAKE (4), Evidence (6) and Account (9).
  Hook logic, terms through a custom agent, and Reason do work in an agy session (rows 2, 3, 5).

## Smallest known fix per gap

1. **agy launch (row 1)**: rex-agents learns an agy kind.
   That means `HARNESS` and the refusal at `/Users/juan/Code/rex-agents/rex_agents/core.py:30,718-720`, chosen by an explicit harness rather than the model prefix, because agy serves `claude-opus-5-5-*` models that the prefix would send to Claude Code (`agy-cli.txt`).
   Its argv is `agy --add-dir <folder> --agent <lead> --model <m> --dangerously-skip-permissions`, with `agy --conversation <id>` for a resume.
   The record id comes from its `SessionStart` hook's `conversationId` (`_hook` kinds at `rex_agents/cli.py:74`).
   Then cos: accept `agy` at `cos/bin/profiles.py:106`, and add an agy branch to `launch_steps` at `cos/bin/cos-start:255-287`.
   Weighed: (a) rex-agents learns agy, keeping one launch, resume and close path; (b) `cos start` opens agy in Rex itself, as `cos chief` does, which needs a second resume, revive and close path; (c) a headless `agy -p` lead, which loses the pane and the human's steering.
   Pick (a).
2. **agy terms (row 2)**: write `<folder>/.agents/agents/<lead>.md` as `agy_folder` does at `cos/chief.py:266-286` (frontmatter at `cos/chief.py:40-48`), and pick `cos/agents/harness/antigravity.md` at `cos/bin/cos-start:236-237`.
   That preface is chief-worded (`cos-chief_reason-network`, `$LEDGER_DIR/chief.json`), so a lead needs its own wording.
3. **agy hook wiring (row 3)**: the lead's plugin `hooks.json`, as at `cos/chief.py:276-283`, without `PreInvocation`.
   Two gaps remain: no `SessionEnd`, and a push past agy's 5 s async cut (`WaitMsBeforeAsync: 5000` in the payload) may miss its subscription, so the lead runs `cos watch <PR url>`.
4. **agy idle WAKE (row 4)**: the doorbell reads the chief's conversation from `chief.json` (`cos/bin/doorbell.py:67-72`) and watches its parent pid (`cos/bin/doorbell.py:36-37`).
   Pass it the lead's conversation instead, and start it from the lead launch as `cos/chief.py:324` does for the chief.
5. **Codex evidence (row 6)**: in `cos/bin/actions.py:23,332`, find `${CODEX_HOME:-~/.codex}/sessions/*/*/*/rollout-*-<id>.jsonl` for `codex:<id>`.
   In `cos/bin/audit.py:52` (`tool_uses`), read a `response_item` `function_call` named `spawn_agent` as a fresh-context call when its `fork_turns` is `none`, timed by the record's `timestamp`.
   The `unverified` line at `cos/bin/cos-evidence:68` then covers only agy.
6. **agy evidence (row 6)**: the same two places, on `~/.gemini/antigravity-cli/brain/<id>/.system_generated/logs/transcript_full.jsonl`, once agy's subagent tool name is measured.
7. **Codex revive --auto (row 7)**: historical, since `cos revive --auto` is gone; the fix was to let `tracked()` at `cos/bin/revive.py:194-205` take a `codex:` conversation whose rollout exists.
   `cos start` always passes the `SessionEnd` hook (`cos/bin/cos-start:274`), so clean exits are marked.
8. **agy revive and resume (rows 7, 8)**: accept the agy record kind at `cos/bin/identities.py:86`, after fix 1.
   With no `SessionEnd`, a clean exit stays unmarked, so `cos revive` could reopen a lead that quit on purpose.
9. **Codex account (row 9)**: a lead-only `CODEX_HOME` setting beside `COS_LEAD_CONFIG` at `cos/bin/cos-start:265-266`.
   The workaround needs no code.
10. **Claude Stop gate on this laptop (row 3)**: the user's `~/.claude/settings.json` has no `Stop` hook for cos, so a Claude lead here is never stop-gated.
    Either add `Stop` (and `PostToolUse`) to the lead's `--settings` at `cos/bin/cos-start:276-279`, as Codex gets them, or rerun `make install`'s hooks.
    The contract shows a hook run twice acts once.

## agy print and plan mode

`agy -p` under `timeout 60` with `--print-timeout 55s --output-format json` exited 0 in 17 s, printing `conversation_id`, `status: SUCCESS`, `num_turns: 4` and token usage (`agy-print.txt`).
The tool shell inherited `ANTIGRAVITY_CONVERSATION_ID`, `LEDGER_AS` and `COS_ROLE`.
Hook `cwd` was the first workspace folder in path order (the `--add-dir` folder), not the directory agy started in.
`--mode` takes `accept-edits`, `auto` or `plan` (`agy-cli.txt`); plan mode was not run.

## History

No Codex, poteto-sol or agy lead appears in the 6 real ledgers here (history from 2026-11-30 on); all 126 recorded leads are `claude-code:`.
Codex ran as reviewers (117 sessions, 112,612,281 tokens), harness-parity probes (20, 2,666,188 tokens) and two-chiefs scratch chiefs (4, 4,048,632 tokens).
agy ran as 8 scratch chiefs.
Quoted from those ledgers: "agy leg blocked by Antigravity 'Individual quota reached'" and "revive --auto still tracks only Claude Code transcripts, so it never resumes Codex leads either way".
The other machine (0xjgv-2) and ledger history before 2026-11-30 were out of reach (`history.txt`).

## Live sessions

- `agy -p`, gemini-4-neon-low, one prompt, 17 s, 12,851 tokens, conversation `292ccf1c-5a39-48fe-96bc-1c0b3de1cc23` (`probes/agy_print.sh`).
- `codex exec`, gpt-6-luna at low effort, one prompt, 12 s, 18,691 tokens, thread `01a23678-9730-7b83-98b7-fd03b688860e` (`probes/codex_exec.sh`).

## Not settled

- WAKE end to end on any harness: that would mean sending Reason mail into a live session; rows 4 and 5 rest on hooks, MCP listings and history.
- agy's fresh-context subagent tool, its account choice, and plan mode.
- A Codex lead in an interactive Rex pane: only `codex exec` ran.
- `tests/cos-start.sh` stopped at its "Sol, no plugin" case (line 788 of the edited file): the profile code under it was mid-edit by another session.
  Every case before it passed, the Codex lead cases at lines 693-725 among them (`claim-hook.txt`).
