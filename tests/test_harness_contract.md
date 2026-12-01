`tests/test_harness_contract.py`: the harness contract, run over each record of `identities.HARNESSES` (Claude Code, Codex, agy), so a new harness is a row the suite covers.
Launch cases run `cos chief --harness <cli>` against a stub of that CLI from a shell that carries another session's identity.
The terms reach the session in that CLI's form (`--append-system-prompt`, `-c developer_instructions`, the `cos-chief` agent) after the harness's preface (`cos/agents/harness/<kind>.md`);
the chief runs at xhigh effort with low verbosity, set per session (`--effort xhigh` and the `Concise` output style, `model_reasoning_effort` and `model_verbosity`, agy's model and `verbosity`), and nothing appears under the fake HOME;
the permission-skip flag is passed;
every hook cos passes runs `cos claim-hook --harness <kind> || true` (Codex's after `PATH=<the launch's PATH>`), on exactly the events cos owns for that harness (Claude Code and Codex all five, Codex with `--dangerously-bypass-hook-trust`, agy all but `SessionEnd`);
the inherited conversation ids and Reason variables are gone, `LEDGER_DIR`, `LEDGER_AS=driver` and `COS_ROLE=chief` are set, and a Codex chief's tool shells get them through `shell_environment_policy.set`;
`chief.json` records the harness, with the conversation only where the harness takes one at launch;
a Codex chief's hook, run by `bash -c` with a `BASH_ENV` and by `zsh -c` (when installed) with a `ZDOTDIR` whose startup file puts a decoy `cos` first on `PATH`, runs the launch's `cos`;
a Codex chief keeps a caller's `-m` and bypass flag as the only ones (codex refuses a repeated option) and turns `--resume <id>` into `codex resume <id>` and a bare `--resume` into `codex resume`, its picker.
Hooks, fed the payloads each harness sent (`tests/fixtures/hooks/<kind>/<Event>.json`, trimmed from the probes) to `cos claim-hook --harness <kind>` against a stub restate ingress: `gh pr merge` is denied in that harness's reply shape and `git status` is not;
a `Stop` that owes a wake is refused with that harness's decision (`block`, `block`, `continue`);
a fresh push subscribes `<kind>:<id>` to its branch;
`SessionStart` under the chief's process writes the conversation into `chief.json` for Codex and agy and leaves a Claude Code chief's record alone;
the captured `SessionEnd` of Claude Code (`/exit`) and of Codex (`/quit`, reason `other`, which Codex sends only on a deliberate exit) marks a clean exit, and a Claude Code `SessionEnd` with reason `other` does not.
Prompts: `cos/agents/cos.md` and `lead.md` name no harness, harness tool, path or id variable, and each harness has its preface.
Each event run twice at once, as a Claude chief whose own settings carry cos's hooks beside its `--settings` runs them: a push subscribes once, both guards deny, a `SessionEnd` leaves one mark.
