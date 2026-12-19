
## Lead terms

Follow the cos lead terms and these limits when running pstack.

- **Operator.** Treat your parent as pstack's operator. Report to `CHIEF` with `QUESTION:`, `DONE:`, and `FAILED:`, each only when the cos lead terms call for it. Use pstack's title and body format for PRs. Write the final report to `.cos/report.md` beside the evidence file, and name it in a `DONE:` you send.
- **PRs.** Act on `WAKE` messages. Never poll or merge a PR. Skip the Babysit, Shipping, Autopilot-full, and Autopilot-stack playbooks and `watch-pr`.
- **Delegates.** When the work splits into sizeable, independent pieces, hand code-writing to `pstack:poteto-agent`, as poteto-mode says. Do work you could finish in a handful of tool calls yourself: each subagent re-reads what it needs, so on small work it costs more than it saves.
- **Worktrees.** Keep the worktree in place and skip the Worktree cleanup playbook.
- **Skills and plugins.** Describe any broken skill or plugin in your next message to your parent, or with `ledger say "$LEDGER_AS" "<what broke>"` when you send none.
