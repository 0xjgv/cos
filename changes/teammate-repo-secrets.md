`cos teammate ask` to a codex or agy teammate no longer refuses a repo that tracks its own codex hooks, `.codex/hooks.json` and `.codex/hooks/`, such as a Stop hook.
The `~/.codex` deny had been applied to repo paths as `.codex/**`, so every such repo was refused.
A file under `.codex/hooks/` is still refused by its name or path there, and the rest of `.codex/` (`config.toml`, which can hold a bearer token, and `history.jsonl`) stays refused.
A secret's name now matches in any case, so `AUTH.JSON` or `prod.PEM` is refused as a case-insensitive disk would open it, while an env template is exempt only by its exact name (`.env.example`, not `.env.EXAMPLE`) and never under a refused dir (`.env.d/.env.sample`, `.ssh/.env.example`).
The deny on your real `~/.codex` is unchanged.
