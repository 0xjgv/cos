The chief runs on Claude Code only: `cos chief --harness codex` and `--harness agy` are gone, and with them the doorbell, which only woke an idle agy chief.
`cos chief --harness` or `--harness=<x>` anywhere before `--`, with any value, `claude` included, prints `cos chief: a chief runs on Claude Code only: --harness is refused` and exits 2, with nothing launched or recorded.
`cos doorbell` is an unknown command: cos prints its usage and exits 2.
Leads on Claude Code or Codex, teammates on any harness, `cos claim-hook --harness <kind>` and `cos start --harness` work as before.
A `chief.json` that a Codex or agy chief wrote (`harness: codex` or `agy`) still reads: `cos chief` never resumes its conversation, refuses while its process runs, looking up its Reason address as that harness's, and names no claude command that would reopen it;
`cos chief --resume <its conversation>` prints `cos chief: <id> is the <codex|agy> chief's conversation, which claude cannot resume: --resume is refused` and exits 2 with the record as it was, and a new chief on that ledger records no `previous`;
with no `LEDGER_DIR`, a chief in a repo whose `cos-<repo dir>` such a chief recorded first still takes `cos-<repo dir>.claude`, and `cos revive --auto` still leaves such a chief alone.
`cos restart-me` in a Codex or agy chief (its `COS_ROLE` is `chief`) prints `cos restart-me: cos cannot restart this <codex|agy> chief: a chief runs on Claude Code only, and no cos command reopens this one; keep running` and exits 2, without telling it to exit;
in a Codex or agy lead or worker it names `rex-agents resume` as before.
A Codex or agy chief that runs through the update keeps running, and nothing reopens it.
An agy chief's doorbell started before the update is its own session: it keeps ringing the chief and appending to `doorbell.log` until that chief exits; this build only starts no new one.
The folder a past agy chief left, `<ledger>/agy/` (its agent, its plugin and `doorbell.log`), is not read or written by this build, and nothing deletes it.
A `cos-<repo dir>.agy` or `cos-<repo dir>.codex` ledger stays, read by `cos queue` and `cos board --all` as any ledger is, and only `LEDGER_DIR` opens a chief on it.
