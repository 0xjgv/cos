- let agents stop/pause/set timers on the heartbeats and other recurrent running tools (make sure to limit this certain safety thresholds). (check where did we see that they let agents do this, other tools that have this pattern) 
- did we capture our comparison of different tools in an artifact? (put it here)
- remove the README from teammates so that we keep the space clean and the explaination on how to use should live somewhere else. 
- this session 3c915ea receives notifications of merged/closed PRs. are these necessary? how expensive is to wake up the chief of staff to let it know about the completion?
- should we expose a command through cos that picks up the agent session outside of cosand starts the PR watching process? 
- what if the chief of staff had a dashboard that calls his attention only when required?
  - option A, kanban board: he sees every lead handling their ticket and only jumps in to answer questions (design, decisions, feedback), fix a blockage, or approve things. he gets notified and picks up each task independently.
  - option B, hooks instead of a dashboard: inject a hook (Stop hook, AskUserQuestion, or others) that fires when a lead needs something (approval, etc) and detects what it is requesting. the chief of staff activates as a stateless coach that steers the agent back to its next best action, and keeps doing so until the PR is merged, when the hook fires a clean up instead.
    - the chief of staff "hook" has access to tools such as "panel" to request help from different harnesses, launch investigations, ask for formal verifications, evidence.
    - the chief of staff "hook" also learns (memory + corrections).
    - this could also go with the PR watching hook that automatically sends events to the lead agent, so the chief of staff does not have to jump in to steer PR corrections and other follow ups.


- a way to capture thoughts quickly in a single place for latter action through voice? shortcut to dump thoughts and an agent writes them down, organizes them in the correct place
- verify if cos profile poteto is actually using the poteto-mode when start
- what if we had a doc that we write down questions and an agent picks up the question 1 at a time and answers it? i find myself starting new sessions over and over to just answer simple things. i fear not to ask a simple question on a running session because it would polute the context and be more token inefficient. what about a global profile (stateless) that picks each question at a time and updates the document with the answer?

- this session is getting 2 WAKE events 0cb870c, why?

- how to accept commands in claude code so that agents are always unblocked?

- make sure our WAKE events are not forcing the agent to act on the feedback without thinking about the ask first (check how the "pr-comments" skill works; maybe we should use the skill on WAKE PR events instead?)

- study this session 16aef68. should we have a command for ack messages so that we don't get messaged again for the same thing?
- introduce something like https://github.com/stagewise-io/klex#klex-bots-learn-and-self-improve-and-keep-their-learnings-organized

- move to opus - high for cos profile and poteto
- success story session ~/.claude-work 0ad6101

- this PR in http://0xjgv-mini.tailee4231.ts.net:19070/ui/state/Owner https://github.com/0xjgv/cos/pull/104 shows up as ready but it has conflicts
