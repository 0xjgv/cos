When cos's own control plane degrades, the chief of the repo it concerns gets one inbox item it can act on, filed by `cos doctor --alert` with `cos flag`, instead of a pop-up for you or silence.
Each item is filed once per incident: `.doctor-alerted.json` keeps its key as it keeps a pop-up's until the problem clears, and an admin query that fails clears no `poller-lag` or `stuck:` key; `cos flag --key` finds the item while it is open.
The canary's pop-up is gone: a failed canary pass is an item for the cos ledger's chief (`cos flag cos`),
keyed `canary:<sha7>:<verdict>` (`defect`, `load` or `unknown`, so a new verdict at one SHA is filed again; `canary:unfetched` when no main was fetched for an hour),
with the pass's log as evidence.
A failed canary check is triaged: each unit its `FAILED:` line names is rerun alone, one after another, through `make test UNITS=<unit>` within the pass's hour, with the load before each.
The item says defect when a unit fails alone, with the end of its output and the line that reproduces it, and load or a flake when every unit passes alone, with the loads; a rerun interrupted before its unit ended is no verdict; `result.json` gains `load` and `triage`.
Before, the 0.16.0 canary at 1351dbf failed 25 units under a load of 84 to 100 on 12 cores, and nothing said whether that was a defect; the three the chief reran alone by hand passed.
On the orchestrator, open tasks' PRs the Poller has not read for two of its reads (2 × `COS_POLL_S`) are one `poller-lag` item for the cos chief, naming the stalest and the load against the cores, which says whether to shed load or look at the Poller.
Before, `cos board` printed `oldest PR read 22m ago` and nothing alerted.
A PR read on time whose flags have stood with no push past two of the Poller's reads plus its task's measured `cos check` time is one `stuck:<hash of the PR and head>` item in its task's ledger, naming the flags, the age, the bound, the lead's pane and what to do;
`PR.last` gains `flags_since`, set from the next read after the update.
Before, #212 sat conflicting for half an hour while its lead fought a 26-minute check, and only its one WAKE said so.
`scripts/test.py` runs a filter that names a unit as that unit alone, so `claim.sh` no longer also runs every `*claim.sh`, and `make test UNITS=<unit>` passes units to it.
