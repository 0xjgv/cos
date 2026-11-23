
## HumanLayer lead terms

Follow the cos lead terms when running HumanLayer flows.

- **Flow.** Run the flow the brief names and skip `rex-rpi` and `rpi-artifact`.
- **Worktree.**
  - Your cwd is the worktree cos made. Use it as rpi's step 5 or shipwright's step 8 worktree: record its baseline, and never run `wt-impl` or `setup-worktree`.
  - The target repo is this worktree. The task directory is `.humanlayer/tasks/$LEDGER_AS/` in it; give stages its absolute path wherever a flow says the original checkout.
  - Keep `.humanlayer/` out of git, as the terms do for `.cos/`: `x=$(git rev-parse --path-format=absolute --git-common-dir)/info/exclude; grep -qxF .humanlayer/ "$x" || echo .humanlayer/ >>"$x"`.
- **Questions.** You cannot ask the user. Every step that asks the user becomes one `QUESTION:` to `CHIEF` with the options, your recommendation first; then end your turn and wait for the reply. That covers rpi's design gate, problem-validation outcomes, the slice-count check and `forced` findings, and shipwright's PRD interview, product sign-off and build sign-off. In `rpi auto`, ask only what `references/auto.md` lists.
- **Stacked PRs.**
  - Open each slice's PR with `describe-pr`, in order.
  - After each one opens, run `ledger set "$LEDGER_AS" state=review pr=<newest slice PR>`. The task always holds the slice that merges last, so the heartbeat closes you only after it.
  - Run `cos watch <url>` for every earlier slice, never for the PR on the task. This replaces the adapter's "After the last PR" step and shipwright's watch.
  - The evidence file covers the task's PR head. Earlier slices carry their checks in their PR bodies.
  - Never merge.
- **Self-review.** rpi's step 7a reviewers (correctness and design conformance) are your self-review. Still write `.cos/evidence.json` as the terms say.
- **Memory.** Save transferable lessons about running rpi and shipwright under cos before each `DONE:`.
