`cos teammate ask` tells every run its clock: the question ends with the minutes left (29) and the UTC time cos stops it, so a codex or Claude reviewer answers with what it has found instead of returning nothing at 30 minutes.
A teammate profile's `thread_effort: <effort>` runs a `--thread` continuation at that effort; the packaged `reviewer` runs a new thread (the full review) at max and a fix-delta round at high.
A reviewer's rules list now sits between a `<<<cos-rules>>>` line and a `<<<end-cos-rules>>>` line, and `cos teammate ask` reads only what sits between them: fenced code outside them is allowed again, and a quoted sample's `## Rules` is never read.
An answer with no marker logs `rules_error` (`the answer holds no <<<cos-rules>>> line`); a log row written before this release reads as it did.
A `reviewer` written before keeps its own `PROFILE.md`: copy the marker paragraph and `thread_effort: high` from `cos/agents/teammates/reviewer.md` into it.
