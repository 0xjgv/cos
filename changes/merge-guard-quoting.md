The merge guard refuses a merge or deploy however its own words are quoted: `gh pr 'merge'`, `gh pr mer\ge`, `gh 'pr' merge`, `gh api -X 'PUT' .../pulls/7/merge` and `python3 'scripts/deploy_web'.py` ran before, because the rules read the raw text;
they now read it again without the quoting of each word of one piece.
It refuses four more merges: an `enablePullRequestAutoMerge` or `enqueuePullRequest` mutation, a `gh api` call of `repos/<owner>/<repo>/merges`, and a PUT to `pulls/<n>/merge` whose number is a variable.
It refuses a deploy script a command's words run, past its variable assignments and wrappers (`AWS_PROFILE=prod python3 deploy_web.py`, `nohup python3 deploy_web.py`, `sudo -u root python3 deploy_web.py`), which ran before.
A command that names nothing costs time linear in its length: 100 KB takes 0.2 s where 24 KB of quotes took 7.5 s (python 3.9.6), since the deploy rule finds a script's name first and looks for its command's start in the 300 characters before it, where a start further back counted before.
The README and the chief's terms now say the guard is a filter over one shell command's text that stops a mistake, not a boundary, and that it reads no script file, MCP tool or Code Mode REPL.
The README also names what else it does not see: a variable or alias, an escape in `$'...'`, a REST call `curl` makes, a push to the default branch, a workflow run.
