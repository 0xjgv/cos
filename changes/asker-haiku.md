The asker runs on Haiku, and each of its model calls carries only its own prompt (`--system-prompt`), the tools Bash and AskUserQuestion, and cos's hooks.
It loads no MCP server, no user, project or local settings file, no auto-memory, no advisor tool and no built-in plugin's tool.
Its first call drops from about 33k tokens of start-up context to about 3k (print mode, measured on Claude Code 2.1.337).
