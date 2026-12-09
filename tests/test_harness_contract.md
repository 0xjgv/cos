`tests/test_harness_contract.py`: the harness contract, its hook cases run over each record of `identities.HARNESSES` (Claude Code, Codex, agy), so a new harness is a row the suite covers.
Launch cases run `cos chief` against a stub `claude` from a shell that carries another session's identity.
The terms reach the chief as `--append-system-prompt` after Claude Code's preface (`cos/agents/harness/claude-code.md`);
the chief runs on Fable at high effort with low verbosity, set per session (`--model fable --effort high` and the `Concise` output style), and nothing appears under the fake HOME;
`--dangerously-skip-permissions` is passed;
every hook cos passes runs `cos claim-hook --harness claude-code || true`, and the chief's `SessionStart` runs `cos terms --hook || true` after it, on exactly the events cos owns (`SessionStart`, `PreToolUse`, `PostToolUse`, `Stop`, `SessionEnd` and `PreCompact`);
the chief also registers the ledger session-start hook.
the inherited conversation ids and Reason variables are gone, and `LEDGER_DIR`, `LEDGER_AS=driver` and `COS_ROLE=chief` are set; `chief.json` records the conversation and no harness.
Hooks,
fed the payloads each harness sent (`tests/fixtures/hooks/<kind>/<Event>.json`, trimmed from the probes) to `cos claim-hook --harness <kind>` against a temp state root's `wakes.db`: `gh pr merge` and a `pkill` are each denied with their reason in that harness's reply shape and `git status` is not;
a `Stop` whose session holds a wake its PR's last read still flags, with `machine.json`'s `stop_gate` at `block`, is refused with that harness's decision (`block`, `block`, `continue`) and the reason naming the PR and its flags;
a fresh push writes `<kind>:<id>` as its branch row's one subscriber;
`SessionStart` under the chief's process writes the conversation into `chief.json` on every harness;
the captured `SessionEnd` of Claude Code (`/exit`) and of Codex (`/quit`, reason `other`, which Codex sends only on a deliberate exit) marks a clean exit, and a Claude Code `SessionEnd` with reason `other` does not.
Prompts: `cos/agents/cos.md`, `brief.md` and `lead.md` name no harness, harness tool, path or id variable, and Claude Code and Codex each have a preface;
`cos.md`'s Requests section has the chief file each promise with `ledger request --promise --when "<terms>"` and give one a trigger with `ledger set <req> when=`,
`brief.md` has a held start's promise as `cos start`'s refusal prints it,
firing on `queue<N`,
and every `ledger` command it names parses under ledger's own parser.
Each event run twice at once, as a Claude chief whose own settings carry cos's hooks beside its `--settings` runs them: a push leaves one subscriber on its branch row, both guards deny, a `SessionEnd` leaves one mark.
