The chief runs on Claude Code only: `cos chief --harness codex` and `--harness agy` are gone, and with them the doorbell, which only woke an idle agy chief.
`cos chief --harness`, with any value, `claude` included, prints `cos chief: a chief runs on Claude Code only: --harness is refused` and exits 2, with nothing launched or recorded.
`cos doorbell` is an unknown command: cos prints its usage and exits 2.
Leads on Claude Code or Codex, teammates on any harness, `cos claim-hook --harness <kind>` and `cos start --harness` work as before.
A `chief.json` that a Codex or agy chief wrote (`harness: codex` or `agy`) still reads: `cos chief` never resumes its conversation, refuses while its process runs, and records its conversation as `previous` once it has exited;
with no `LEDGER_DIR`, a chief in a repo whose `cos-<repo dir>` such a chief recorded first still takes `cos-<repo dir>.claude`, and `cos revive --auto` still leaves such a chief alone.
`cos restart-me` in a Codex or agy session names `rex-agents resume` whatever its role, since no `cos chief` line reopens it.
A Codex or agy chief that runs through the update keeps running, but no doorbell rings it and nothing reopens it.
The folder a past agy chief left, `<ledger>/agy/` (its agent, its plugin and `doorbell.log`), is no longer read or written, and nothing deletes it.
A `cos-<repo dir>.agy` or `cos-<repo dir>.codex` ledger stays, read by `cos queue` and `cos board --all` as any ledger is, and only `LEDGER_DIR` opens a chief on it.
