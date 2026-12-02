`cos side --open [<ledger>]` puts the chief's side pane back beside a ledger's live chief from any terminal, an agent's included, as `cos chief` opens it at launch: a live pane is reused, a husk replaced, and a new one opens unfocused, a third of the chief's tab.
The ledger is a name under the state root, a directory (an argument with a `/`), else `LEDGER_DIR`, else the repo's own.
It prints the pane and whether it opened, reused or replaced it;
with no ledger, no chief recorded, a chief that exited, one started outside Rex or a pane Rex no longer has, it refuses and says how to fix it: `cos chief`, the `cos chief --resume` line, or `cos side <ledger>` to run in a terminal of your own.
Before, only a chief's launch opened the pane.
