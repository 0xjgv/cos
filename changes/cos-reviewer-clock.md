`cos teammate ask` tells every run its clock: the question ends with the minutes left (29) and the UTC time cos stops it, so a codex or Claude reviewer answers with what it has found instead of returning nothing at 30 minutes.
A teammate profile's `thread_effort: <effort>` runs a `--thread` continuation at that effort; the packaged `reviewer` runs a new thread (the full review) at max and a fix-delta round at high.
A reviewer's rules list now sits between a `<<<cos-rules>>>` line and a `<<<end-cos-rules>>>` line,
the answer's last,
with `## Rules` first,
and `cos teammate ask` reads only what sits between that end and the one start between it and the end before it: fenced code before them is allowed again,
and a quoted sample's `## Rules` is never read.
An answer with no marker logs `rules_error` (`the answer holds no <<<cos-rules>>> line`),
one with text after the end marker `the answer's last line is not <<<end-cos-rules>>>`,
one whose block two start markers open or none `more than one <<<cos-rules>>> line opens the block that ends the answer` or `no <<<cos-rules>>> line opens the block that ends the answer`,
and one whose block does not start with `## Rules` `the block's first line is not ## Rules`;
a log row written before this release reads as it did.
A `reviewer` written before keeps its own `PROFILE.md`: copy the marker paragraph from `cos/agents/teammates/reviewer.md` into it, and `thread_effort: high` too when it runs on the packaged `codex:gpt-6.2-astra:max` harness; a reviewer on a harness of its own keeps its own effort, within its cap.
`cos teammate new <role> --harness <spec>` drops the role's `thread_effort` line along with its harness.
