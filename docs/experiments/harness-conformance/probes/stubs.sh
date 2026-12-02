# Sourced by launch.sh and account.sh: env.sh, then a stub rex-agents (the real one's launch --help, no workers),
# a stub wt-impl, a scratch repo and brief, and start/plain/sol, cos start --dry-run against them.
source "$(dirname "$0")/env.sh"
unset COS_DEFAULT_PROFILE
real_home=$HOME
export HOME=$SCRATCH/home  # cos start asks $HOME/.reason/bin/reason-network for the parent; there is none here
mkdir -p "$HOME"
real_rex=/Users/juan/.local/bin/rex-agents
"$real_rex" launch --help >"$SCRATCH/rex-launch-help.txt" 2>&1
cat >"$SCRATCH/bin/rex-agents" <<SH
#!/bin/sh
[ "\$1 \$2" = "launch --help" ] && { cat "$SCRATCH/rex-launch-help.txt"; exit 0; }
[ "\$1" = status ] && { echo '{"workers": []}'; exit 0; }
echo "stub rex-agents: \$*" >&2; exit 1
SH
chmod +x "$SCRATCH/bin/rex-agents"
cat >"$SCRATCH/bin/wt-impl" <<'SH'
#!/bin/sh
echo "$PWD/.worktrees/$1"
SH
chmod +x "$SCRATCH/bin/wt-impl"
git init -q "$SCRATCH/repo"
git -C "$SCRATCH/repo" commit -q --allow-empty -m init
printf 'Probe brief.\n' >"$SCRATCH/brief.md"
start() { bash "$repo/cos/bin/cos-start" "$@" --repo "$SCRATCH/repo" --brief "$SCRATCH/brief.md" --done "probe" --dry-run; }
plain() { start "$@" --profile default; }
sol() { HOME=$real_home start "$@"; }
