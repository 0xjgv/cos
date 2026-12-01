`tests/cos-evidence.sh`: `cos evidence` accepts a valid file at the PR head, printing its review places and open risks one line each, and refuses a stale SHA, a failing criterion, no review place (none, missing, four, an empty `why`), a missing file, malformed JSON, a schema gap and another PR.
For the brief check it refuses a lead transcript with no fresh-context `Agent` call after the evidence SHA's commit time: none at all, one only before it, or a `fork` after it;
it passes one after it, in the main transcript or a subagent's, and names it;
and it passes with an `unverified: brief check` line when the SHA is not a commit in the worktree or the lead's transcript is not on this machine (another conversation, or a Codex lead).
