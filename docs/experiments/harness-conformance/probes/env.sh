# Sourced by each probe: a scratch state root, closed Restate ports, no Reason, and the source tree's cos first.
# SCRATCH defaults to a fresh temp dir; nothing here points at ~/.local/state/cos or this machine's restate-server.
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
repo=$(cd "$here/../../../.." && pwd -P)
SCRATCH=${SCRATCH:-$(mktemp -d "${TMPDIR:-/tmp}/conformance.XXXXXX")}
mkdir -p "$SCRATCH/ledger" "$SCRATCH/state" "$SCRATCH/bin"
export LEDGER_DIR=$SCRATCH/ledger
export XDG_STATE_HOME=$SCRATCH/state COS_STATE=$SCRATCH/state/cos
export COS_RESTATE_INGRESS=http://127.0.0.1:9 COS_RESTATE_ADMIN=http://127.0.0.1:9
export REASON_NETWORK=$SCRATCH/no-reason-network
# The source tree's cos: `cos` on PATH runs cos/cli.py from this worktree.
cat >"$SCRATCH/bin/cos" <<SH
#!/bin/sh
exec python3.13 -c 'import sys; sys.path.insert(0, sys.argv[1]); sys.argv = sys.argv[1:]; sys.argv[0] = "cos"; from cos.cli import main; sys.exit(main())' "$repo" "\$@"
SH
chmod +x "$SCRATCH/bin/cos"
export PATH=$SCRATCH/bin:$PATH
banner() { printf '\n===== %s\n$ %s\n' "$1" "$2"; }
run() { local label=$1; shift; banner "$label" "$*"; "$@" 2>&1; printf '[exit %s]\n' "$?"; }
