Every teammate answer's run is told its time limit and the UTC second it ends in its prompt, so a long review answers with what it has before the 30-minute cut instead of returning nothing.
A teammate's `PROFILE.md` may name `thread_effort: <effort>`, the effort of a `--thread` continuation; the packaged `reviewer` runs a new thread (the full review) at max and a continuation (a fix-delta round) at high, so a full review restarted on a replacement thread goes without `--thread`.
A reviewer ends its answer with its `## Rules`,
`## Writers` and `## Deleting paths` between a line `<<<cos-rules>>>` and a last line `<<<end-cos-rules>>>`,
and `cos teammate ask` reads only what sits between them: a finding may fence code again,
and a quoted sample is never read as the reviewer's rules.
An answer with no marker logs `rules_error` `the answer holds no <<<cos-rules>>> line`; log rows written before keep their shape and read as before.
`cos evidence`'s refusal for an answer with no rules names the re-ask first, then the marker and all three sections; `cos queue`'s row, cut at 200 characters, keeps the re-ask and the `cos help teammate` reference for a reviewer's name of up to 32 characters.
A `reviewer` written before keeps its own `PROFILE.md`: copy the format paragraph from `cos/agents/teammates/reviewer.md` into it, and its `thread_effort` line too unless the harness is an agy model ID that carries its level, which takes no effort.
The lead terms say a line the harness cannot parse stalls only a harness that prompts.
