`tests/cos-start-profiles.sh` (it sources `tests/cos-start.bash`, then makes the accounts `tests/cos-start-launch.sh` makes): a lead's profile and harness.
A user profile's harness, skills and plugins are in the launch and its `harness=` field, a skill only the launch worktree holds turned off too; `--harness` overrides it, recorded with `why=`, and is refused when malformed.
A user profile's `memory` key is ignored: its settings are the lead's, and no memory folder is made.
`--harness` needs `--why` (refused without it, and an empty, blank or multi-line `--why` refused before any change).
The default limits refuse `--harness claude:fable:max` before any change, naming the limits file and the one rule it breaks (`*` yields to `claude-fable-*`);
a todo task whose ask to the human names `limit_override=claude-fable-*:xhigh` starts on Fable at `xhigh` only once a human decision approves that ask (a `limit_override` task field alone allows nothing).
A codex harness launches with no Claude flags on a bare user profile, its terms the Codex preface (`cos/agents/harness/codex.md`), `lead.md` and the profile's, and no `COS_TERMS`;
it gets cos's hook on each event as `--config hooks.<Event>=`,
its command `PATH=<the lead's PATH> cos claim-hook --harness codex || true`,
and `--config memories.generate_memories=false`,
so it writes none of Codex's shared memories,
which keeps that PATH under a startup file (`BASH_ENV`) that puts a decoy first,
and a Codex lead is refused before any change by a rex-agents without `--config`.
An overlay with keys and no terms puts its permission mode in the launch, the terms ending with `PROFILE.md`'s; a sed that fails on `PROFILE.md` fails the terms step at the end of a brief (an old rex-agents) though the sed on `LEAD.md` after it succeeds.
A profile's `permission_mode` is the launch's `--permission-mode`, `--dry-run` too, `bypassPermissions` with no such field, and an unknown mode is refused before any change.
A start with no `--profile` is the same as `--profile lead` and `--profile poteto`, `COS_DEFAULT_PROFILE` ignored;
`--profile default` is refused before any change, naming the change, a new start's `--profile poteto-sol` is refused, naming `--harness codex:gpt-6.2-sol:high --why <reason>`, and `--harness` overrides the lead's harness.
`--harness codex:gpt-6.2-sol:high` runs the lead's Codex overlay: its shared heading once,
then the overlay's terms with no frontmatter and none of the Claude overlay's,
the Codex plugin's installed cache filled in,
the Codex skill and adapter inlined in order through `--append-system-prompt-file` even with a legacy brief,
which stays as it was,
no Claude flags,
and the caller's `CODEX_HOME` passed on;
it is refused before any change with no enabled plugin, with `--account` (a Codex lead takes none), or with a rex-agents without `--append-system-prompt-file`.
`cos terms --hook`, from the task's fields, prints nothing with the digest of the terms file cos start wrote, and with another digest names a file that holds the same terms, for the lead on Codex and on Claude Code.
A caller's `COS_STATE` is passed on to the lead, with the deny rules under it, so `cos terms --hook` reads the same repo memory.
Every start records the resolved model ID and effort as `model=` and `effort=`: a profile's, a `--harness`'s and a Codex harness's.
A rex-agents without `--append-system-prompt-file` puts the terms at the end of the brief, once, with the code-mode terms last and no terms file; a rerun on a brief that already holds them keeps them there once, with no `COS_TERMS` and no `cos terms` reload.
