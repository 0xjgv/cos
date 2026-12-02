A profile runs on whichever harness the chief picks with `--harness`, so `poteto-sol` is gone: `cos start --profile poteto --harness codex:gpt-6.2-sol:high --why "<reason>"` launches what `--profile poteto-sol` did, and `cos profile poteto --harness codex:gpt-6.2-sol:high` opens it by hand.
A profile declares what each harness needs in an overlay beside `PROFILE.md`, `claude.md` or `codex.md`, in the same shape: on that harness its keys win over `PROFILE.md`'s and its terms follow `PROFILE.md`'s, before `LEAD.md`.
A profile with overlays runs on their harnesses alone, and `--harness` of another kind refuses.
`cos profiles` lists the harnesses each profile's overlays run on, with each overlay's `use_when` and `avoid_when`, and `cos doctor` checks each of them.
A lead's `--harness agy:…` now says why agy cannot run a lead (rex-agents cannot launch, resume or revive it), rather than calling it an unknown harness.
A task recorded with `profile=poteto-sol` still resumes a live conversation, but `cos start --recover` cannot relaunch a lost one until the chief runs `ledger set <task> profile=poteto`.
