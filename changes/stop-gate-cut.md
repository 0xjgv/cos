The Stop gate is gone: no session's stop is recorded or refused, and `cos claim-hook` does nothing on a `Stop` event.
`cos start` and `cos chief` register no `Stop` hook; a `Stop` entry for `cos claim-hook` in a Claude Code `settings.json` can go too.
`cos machine` takes no `--stop-gate`, and a `stop_gate` left in `machine.json` changes nothing.
A wake left unanswered still goes to the next subscriber after its ack delay, and `stops.jsonl` stays where it is, unread.
