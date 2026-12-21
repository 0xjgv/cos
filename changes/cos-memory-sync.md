`cos memory sync` syncs a repo's chief memory folder between the human's machines through a git remote the human makes: `--remote <url>` once per machine joins the folder to it,
`cos chief` syncs before Claude Code reads the folder and pushes each turn's writes from a `Stop` hook,
and `cos memory prune` and `migrate` sync at their end;
a note both machines changed keeps both versions, and `MEMORY.md` merges by line;
a folder holding a link does not sync until the link is gone.
