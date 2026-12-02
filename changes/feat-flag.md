New `cos flag <ledger|repo> "<issue>" [--evidence <path>]... [--key <key>]`: any agent on this machine files a defect it found in another repo's code,
cos's own included,
as an open inbox item in that repo's chief's ledger,
and rings that chief at its live Reason address,
never at a session name that may have gone stale.
The target is a ledger's name, `cos-<target>`, a directory or `owner/repo` (a GitHub URL too), resolved through each chief's `chief.json`; several ledgers or none is refused, since a ledger lives on its chief's machine.
The item names the sender (ledger, `LEDGER_AS`, conversation, repo, branch, commit) and each evidence path, and is keyed by the ledger and the issue, so the same issue flagged again finds the open item and rings no one.
The lead and chief terms now send another repo's defect there with `cos flag` instead of fixing it in their own PR, and the chief triages a `FLAG` item in `ledger inbox`.
