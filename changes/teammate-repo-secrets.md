`cos teammate ask` to a codex or agy teammate no longer refuses a repo that tracks its own `.codex/` project config, such as a `.codex/hooks.json` Stop hook.
The `~/.codex` deny had been applied to repo paths as `.codex/**`, so every such repo was refused.
A file in a repo is still refused by its name (`auth.json`, `.credentials.json`, `.env*` but its templates, `*.pem`, `*.key`, `.netrc`) or its path (`.ssh/`, `.aws/`, `.config/`, `.reason/`, `.docker/`), and the deny on your real `~/.codex` is unchanged.
