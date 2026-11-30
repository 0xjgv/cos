The lead terms tell a lead to write multi-step shell to a script file and run it with `bash <file>`, and to pass that rule to its subagents, since Claude Code prompts on a command it cannot parse even under `bypassPermissions` and that prompt stalls an unattended lead.
The chief prompt sets how the chief answers a lead's permission prompts relayed over Reason with `rex-agents answer`: allow reads, tests and commands confined to the lead's worktree or a scratchpad;
deny, with a reason the lead can act on, deletes or overwrites outside those and commands it cannot parse;
and leave merges, deploys, prod changes and anything that leaves our systems to the human.
