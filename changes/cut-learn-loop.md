The learn loop is gone: `cos retro`, `cos distill`, `cos cost`, `cos improve`, `cos prompt distill` and the suggestion box (`cos flag --idea`, and its triage in each distill run) are removed, with the offline wake-triage experiment (`scripts/wake_triage.py`).
`cos serve` no longer runs `cos improve decisions` and `cos distill` at the weekend, and `cos doctor` no longer reports a failed or late distill from `.distill-failed` or `.distill-ran`.
Running `cos retro`, `cos distill`, `cos cost` or `cos improve` prints the command index and exits 2, as any unknown command does; `cos prompt distill` is an invalid prompt name and exits 2.
`cos flag <ledger|repo> "<issue>"` files defects as before; `--idea` and `--problem` are refused as unknown options.
Files a past run left under `<state root>/distill/`, `<state root>/improve/` and each ledger's `actions.jsonl` are no longer read or written, and nothing deletes them.
