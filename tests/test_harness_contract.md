`tests/test_harness_contract.py`: the harness contract, its hook cases run over each record of `identities.HARNESSES` (Claude Code, Codex, agy), so a new harness is a row the suite covers.
Launch cases run `cos chief` against a stub `claude` from a shell that carries another session's identity.
The terms reach the chief as `--append-system-prompt` after Claude Code's preface (`cos/agents/harness/claude-code.md`);
the chief runs on Fable at high effort with low verbosity, set per session (`--model fable --effort high` and the `Concise` output style), and nothing appears under the fake HOME;
`--dangerously-skip-permissions` is passed;
every hook cos passes runs `cos claim-hook --harness claude-code || true`, and the chief's `SessionStart` runs `cos terms --hook || true` after it, on exactly the events cos owns (all six, `UserPromptSubmit` included, and `PreCompact`);
the chief also registers the ledger session-start hook.
the inherited conversation ids and Reason variables are gone, and `LEDGER_DIR`, `LEDGER_AS=driver` and `COS_ROLE=chief` are set; `chief.json` records the conversation and no harness.
Hooks,
fed the payloads each harness sent (`tests/fixtures/hooks/<kind>/<Event>.json`, trimmed from the probes) to `cos claim-hook --harness <kind>` against a temp state root's `wakes.db`: `gh pr merge` and a `pkill` are each denied with their reason in that harness's reply shape and `git status` is not;
a `Stop` whose session holds a wake its PR's last read still flags, with `machine.json`'s `stop_gate` at `block`, is refused with that harness's decision (`block`, `block`, `continue`) and the reason naming the PR and its flags;
a fresh push writes `<kind>:<id>` as its branch row's one subscriber;
`SessionStart` under the chief's process writes the conversation into `chief.json` on every harness;
the captured `SessionEnd` of Claude Code (`/exit`) and of Codex (`/quit`, reason `other`, which Codex sends only on a deliberate exit) marks a clean exit, and a Claude Code `SessionEnd` with reason `other` does not.
Requests,
fed each harness's per-prompt payload (`UserPromptSubmit`, agy's `PreInvocation` with `invocationNum` 0) under a chief's environment with the source tree's `ledger` on PATH: a human prompt files one request `req-1` holding the text,
keyed `<kind>:<conversation>:<turn>` (`prompt_id`, `turn_id`, `initialNumSteps`),
and a second run for the same turn files nothing;
a prompt past the argv limit (2 MiB, over Linux's 128 KiB per argument and macOS's 1 MiB in all) is filed whole;
only Claude Code's hook prints the id, as `additionalContext`, and only for a new request;
a payload with no turn files its request without a key;
a `<task-notification>` or `<reason-message>` wake, `/compact` (with an argument too), `/clear`, a `<command-name>/compact` tag, a reopen's `cos: ` first prompt, a blank prompt and agy's later invocations of a turn file nothing;
a lead (`LEDGER_DIR` without `COS_ROLE=chief`) and a chief without `LEDGER_DIR` file nothing, not even in the git repository of the hook's cwd;
a `ledger` that hangs ends the hook within 4.5 s with a `timed out` line in the `hook.log` beside the ledger, and a reply the hook cannot read (not JSON, a list, no `task`, `null`) leaves a `bad reply` line there and prints nothing.
Prompts: `cos/agents/cos.md` and `lead.md` name no harness, harness tool, path or id variable, and Claude Code and Codex each have a preface;
`cos.md`'s Requests section has the chief file each promise with `ledger request --promise --when "<terms>"` and give one a trigger with `ledger set <req> when=`,
a held start's promise as `cos start`'s refusal prints it,
firing on `queue<N`,
and every `ledger` command it names parses under ledger's own parser.
Each event run twice at once, as a Claude chief whose own settings carry cos's hooks beside its `--settings` runs them: a push leaves one subscriber on its branch row, both guards deny, a `SessionEnd` leaves one mark.
