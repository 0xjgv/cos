The `opus` alias in a harness spec now names `claude-opus-5-6`, no longer `claude-opus-5-5`.
A lead or `cos profile` on the default harness, `claude:opus:high`, runs on it, as does one whose `--harness` or matching `leads.json` entry says `claude:opus:<effort>`, and a teammate whose profile says `claude:opus:<effort>` or names no harness; each keeps its effort.
A task that recorded `model=claude-opus-5-5` keeps it: `cos start --recover` relaunches it and `cos revive` resumes it on that model, and `claude:claude-opus-5-5:<effort>` still picks it.
A chief started with `cos chief --model opus` is not moved by this: cos hands the alias to Claude Code, which names the model itself (2.1.354 gives `claude-opus-5-6`).
