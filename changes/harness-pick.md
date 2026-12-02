A profile runs on whichever harness the chief picks with `--harness`, so `poteto-sol` is gone: `cos start --harness codex:gpt-6.2-sol:high --why "<reason>"` launches what `--profile poteto-sol` did, and `cos profile lead --harness codex:gpt-6.2-sol:high` opens it by hand.
A profile declares what each harness needs in an overlay beside `PROFILE.md`, `on-claude.md` or `on-codex.md`, in the same shape: on that harness its keys win over `PROFILE.md`'s and its terms follow `PROFILE.md`'s, before `LEAD.md`.
A profile with overlays runs on their harnesses alone, and `--harness` of another kind refuses.
`cos profiles` lists the harnesses each profile's overlays run on, with each overlay's `use_when` and `avoid_when`, and `cos doctor` checks each of them.
A `--harness agy:…` in `cos start`, `cos profile` or a teammate now says that cos launches agy only as a chief, since rex-agents cannot launch, resume or revive an agy session (it takes only `claude-*` and `gpt-*` models), rather than calling it an unknown harness.
A new `cos start --profile poteto-sol` refuses and names `--harness codex:gpt-6.2-sol:high --why <reason>`.
`poteto` is now `lead`, every lead's profile: `cos start` with no `--profile` runs it, so the plain lead is gone, and `--profile default` refuses, naming the change.
Pass `--profile` only for another profile, such as `tester` or `humanlayer`.
`COS_DEFAULT_PROFILE` is gone, and a shell that still sets it changes nothing: delete it from your shell profile.
`cos start --recover` relaunches a task recorded as `poteto`, as `poteto-sol` or with no profile (a plain lead's) as `lead`, and records `profile=lead`; a `poteto-sol` task that recorded no harness, model or effort relaunches on `codex:gpt-6.2-sol:high`.
`lead` keeps its memory in `profiles/lead/memory` under the state root, so move `profiles/poteto/memory` there before the first lead starts on this build.
A machine whose lead config lacks the pstack Claude Code plugin now refuses every `cos start` with no `--profile`, and `cos doctor` reports that as a problem.
So does an account (`cos start --account <name>`) without it: `cos doctor`'s account check reports it as a problem, no longer a note.
A Codex lead on the `lead` profile, any `--harness codex:…` with no `--profile` and a recovered Codex task that recorded no profile included, now needs the pstack Codex plugin (`pstack@pstack-claude`) installed and enabled.
An overlay's `gaps:` names what a lead on its harness lacks of the lead contract, with the chief's workaround for each, and `cos profiles` prints it as `<harness> gaps:`; the packaged `lead`'s Codex overlay lists the brief check, revive and account gaps.
