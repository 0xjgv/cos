`cos chief` now starts its chief on Claude Opus 5.6 (`claude-opus-5-6`, the ID an `opus` harness spec names) at effort `medium`, no longer on Fable at `high`.
A `--model` or `--effort` you give still wins.
A running chief moves at its next reopen, unless its `chief.json` `args` pin another `--model` or `--effort`, which the reopen keeps.
