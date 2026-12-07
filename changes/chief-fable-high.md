`cos chief` launches the chief on Fable at high effort (`--model fable --effort high`) instead of Opus at `xhigh`.
A reopen that names the recorded chief's conversation, by hand too (plain `cos chief` or `cos chief --resume <its id>`), keeps the `--model` and `--effort` `chief.json` recorded, so a chief recorded on `--model opus` stays on it; a `--model` or `--effort` the caller gives still wins.
