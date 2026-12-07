`cos chief` launches the chief on Fable at high effort (`--model fable --effort high`) instead of Opus at `xhigh`.
Every reopen of the recorded chief's conversation,
plain `cos chief`,
`cos chief --resume <its id>` or `cos restart-stale`'s line,
passes the flags `chief.json` recorded after cos's,
and the caller's after those: a recorded `--model` or `--effort` beats the default,
and one the caller gives beats both.
Before, a reopen by hand dropped the recorded flags.
