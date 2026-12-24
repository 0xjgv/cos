`tests/cos-start-harness.sh` (it sources `tests/cos-start.bash`, then makes the accounts `tests/cos-start-launch.sh` makes): a lead's harness.
`--harness` overrides the lead's harness, recorded with `why=`, and is refused when malformed.
`--harness` needs `--why` (refused without it, and an empty, blank or multi-line `--why` refused before any change).
The default limits refuse `--harness claude:fable:max` before any change, naming the limits file and the one rule it breaks (`*` yields to `claude-fable-*`);
a todo task whose ask to the human names `limit_override=claude-fable-*:xhigh` starts on Fable at `xhigh` only once a human decision approves that ask (a `limit_override` task field alone allows nothing).
A codex harness launches with no Claude flags, its terms the Codex preface (`cos/agents/harness/codex.md`), `lead.md`, the lead's Codex overlay, `LEAD.md` and the Codex plugin's files, and no `COS_TERMS`;
it gets cos's hook on each event as `--config hooks.<Event>=`,
its command `PATH=<the lead's PATH> cos claim-hook --harness codex || true`,
with the ledger session-start hook alongside the Codex SessionStart hook,
whose pinned ledger and actor survive a shell startup file that sets different values,
and `--config memories.generate_memories=false`,
so it writes none of Codex's shared memories,
which keeps that PATH under a startup file (`BASH_ENV`) that puts a decoy first,
and a Codex lead is refused before any change by a rex-agents without `--config`.
A sed that fails on the overlay fails the terms step at the end of a brief (an old rex-agents) though the sed on `LEAD.md` after it would succeed.
That stub `sed` passes its other calls to the sed after its own directory (`cos/shims/next-path.sh`), so a shim on PATH that searches PATH again never finds the stub.
`--harness codex:gpt-6.2-sol:high` runs the lead's Codex overlay: its heading once,
then the overlay's terms with no frontmatter and none of the Claude overlay's,
the Codex plugin's installed cache filled in,
the Codex skill and adapter inlined in order through `--append-system-prompt-file` even with a legacy brief,
which stays as it was,
no Claude flags,
and the caller's `CODEX_HOME` passed on;
it is refused before any change with no enabled plugin, with `--account` (a Codex lead takes none), or with a rex-agents without `--append-system-prompt-file`.
`cos terms --hook`, from the task's fields, prints nothing with the digest of the terms file cos start wrote, and with another digest names a file that holds the same terms, for the lead on Codex and on Claude Code; a start records no `profile` field.
A caller's `COS_STATE` is passed on to the lead, with the deny rules under it, so `cos terms --hook` reads the same repo memory.
Every start records the resolved model ID and effort as `model=` and `effort=`: the default harness's, a `--harness`'s and a Codex harness's.
A rex-agents without `--append-system-prompt-file` puts the terms at the end of the brief, once, with the code-mode terms last and no terms file; a rerun on a brief that already holds them keeps them there once, with no `COS_TERMS` and no `cos terms` reload.
With no `--harness`, a start runs on its repo's entry in `leads.json`, matched by the repo's `origin` remote, and records it as `harness=`, `model=` and `effort=`.
A Codex launch records the package's build stamp in `cos_build` and its terms file's digest in `terms_digest`, alongside the existing release version in `sha`.
A Codex dry run prints the same commands, terms digest included, before its worktree is made and after.
A source checkout and an embedded brief produce `unknown` for their build and terms digest respectively.
