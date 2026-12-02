# agy's CLI surface for a lead: print mode and its time limit, plan mode, resume by id, agents, models. Help and
# listings only; no turn runs (agy_print.sh holds the one live turn).
source "$(dirname "$0")/env.sh"
cd "$SCRATCH" || exit 1
run "agy --version" agy --version
run "agy --help" agy --help
run "agy models (names only; note the claude-* ids rex-agents would route to Claude Code)" timeout 30 agy models
run "agy conversations --help" timeout 20 agy help conversations
rm -rf "$SCRATCH"
