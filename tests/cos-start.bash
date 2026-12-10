# Sourced by each tests/cos-start-*.sh: the stubs, temp dirs and helpers they share. Each part sourcing it gets its own
# temp dir, stub ingress and repo.
set -euo pipefail
unset LEDGER_DIR LEDGER_AS COS_LOAD_MAX COS_LEADS_MAX COS_QUEUE_MAX
PATH=$(printf '%s\n' "$PATH" | tr : '\n' | grep -v '/cos/shims$' | paste -sd : -)

root=$(cd "$(dirname "$0")/../cos" && pwd)
# A lead's terms ($2 codex for a Codex lead's, else a Claude lead's): its harness preface, lead.md under its parent's
# address, then the poteto lead's terms (its harness overlay, LEAD.md), the files it inlines and, last, its repo's
# memory, read-only: the test repo has no
# origin until the recover tests add one (mem_key), so its chief's folder is cos-<main checkout dir>, which no chief
# has made. In its settings Claude Code's own memory off and every edit under the state root's memory folders denied,
# cos's merge guard and, on SessionStart, cos terms, which compares the terms it would render now with COS_TERMS, the
# terms file's digest, and Remote Control off.
memory_terms() {
  printf '\n## Repo memory\n\nThis repo'"'"'s memory is in `%s`, read-only to you.\n\nMEMORY.md is empty.\n' \
    "$HOME/.local/state/cos/memory/${mem_key:-cos-myrepo}"
}
lead_terms() {
  local kind=claude-code plugin=$pstack inline=("$pstack/skills/poteto-mode/SKILL.md" "$pstack/docs/harness/claude-code.md")
  [[ ${2-} != codex ]] || kind=codex plugin=${sol_skill%/skills/poteto-mode} inline=("$sol_skill/SKILL.md" "$sol_skill/references/codex-tools.md")
  cat "$root/agents/harness/$kind.md"; echo; sed "s#CHIEF#$1#g" "$root/agents/lead.md"
  local fill=(-e "s#CHIEF#$1#g" -e "s#PLUGIN#$plugin#g")
  sed -e '1,/^---$/d' "${fill[@]}" "$root/agents/poteto/on-${kind%-code}.md"
  sed "${fill[@]}" "$root/agents/poteto/LEAD.md"
  awk 'FNR == 1 { print "" } 1' "${inline[@]}"
  memory_terms
}
guarded() { jq -c --arg s "$HOME/.local/state/cos" '. + {autoMemoryEnabled: false,
  permissions: {deny: ["Edit(/\($s)/memory/**)", "Edit(/\($s)/profiles/*/memory/**)"]}} |
  .hooks.PreToolUse += [{matcher: "Bash", hooks: [{type: "command", command: "cos claim-hook --harness claude-code || true"}]}] |
  .hooks.SessionStart += [{hooks: [{type: "command", command: "cos terms --hook || true", timeout: 30}]}] |
  .hooks.SessionStart += [{hooks: [{type: "command", command: "ledger _hook session-start --channel-only || true"}]}] |
  .remoteControlAtStartup = false' <<<"$1"; }
digest() { shasum -a 256 <"$1" | cut -c 1-16; }
# cos terms renders a lead's terms from the fields cos start records on its task (the stub ledger keeps them in
# tasks/<task>.json): cos terms --hook on the digest of the terms file cos start wrote prints nothing, and on another it
# names a file under the state root of the lead's ledger (LEDGER_DIR's parent, as for cos claim-hook) holding the same
# bytes.
hook() { COS_ROLE=lead LEDGER_AS=$1 COS_TERMS=$2 "$root/bin/terms.py" --hook </dev/null; }
same_terms() {
  local d dir
  d=$(digest "$2") dir=$(cd "$(dirname "$LEDGER_DIR")" && pwd -P)/.sessions/terms
  [[ -z $(hook "$1" "$d") ]] && grep -qF -- "read $dir/$d.md in full" <(hook "$1" 0123456789abcdef) && cmp -s "$dir/$d.md" "$2"
}
tmp_raw=$(mktemp -d "${TMPDIR:-/tmp}/cos-start-test.XXXXXX")
tmp=$(cd "$tmp_raw" && pwd -P)
ingress=
trap '[[ -z $ingress ]] || { kill "$ingress"; wait "$ingress"; } 2>/dev/null || true; rm -rf "$tmp"' EXIT

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

# A stub restate-server: cos queue reads its admin /query (the rows in query.json, else none), and anything
# else sent is logged, so a start that sends to Restate fails. It exits when its stdin, a FIFO this shell holds open
# as fd 9, closes: when this test dies, by SIGKILL too.
mkfifo "$tmp/hold"
exec 9<>"$tmp/hold"
python3 -c 'import http.server, json, os, sys, threading
threading.Thread(target=lambda: (sys.stdin.read(), os._exit(0)), daemon=True).start()
class Ingress(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("content-length") or 0))
        if self.path == "/query":
            rows = os.path.join(os.path.dirname(sys.argv[1]), "query.json")
            data = open(rows, "rb").read() if os.path.exists(rows) else b"{\"rows\": []}"
            self.send_response(200)
            self.end_headers()
            self.wfile.write(data)
            return
        with open(sys.argv[1], "a") as log:
            log.write(json.dumps({"path": self.path, "idem": self.headers.get("idempotency-key"), "body": json.loads(body)}) + "\n")
        self.send_response(202)
        self.end_headers()
        self.wfile.write(b"{}")
    def log_message(self, *args):
        pass
server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Ingress)
print(server.server_port, flush=True)
server.serve_forever()' "$tmp/ingress.log" >"$tmp/ingress.port" <"$tmp/hold" 9>&- &
ingress=$!
for _ in {1..50}; do [[ -s $tmp/ingress.port ]] && break; sleep 0.1; done
export COS_RESTATE_INGRESS=http://127.0.0.1:$(cat "$tmp/ingress.port") COS_RESTATE_ADMIN=http://127.0.0.1:$(cat "$tmp/ingress.port")

mkdir -p "$tmp/bin" "$tmp/tasks" "$tmp/home/.reason/bin"
cat >"$tmp/bin/ledger" <<'SH'
#!/bin/sh
case "$1" in
  _hook) [ "${LEDGER_AS:-}" = "${COS_TEST_EXPECT_ACTOR:-}" ] || exit 1
         exec python3.13 -c 'import sys; sys.path.insert(0, sys.argv.pop(1)); from cos.ledger.cli import main; sys.exit(main())' "$COS_TEST_SOURCE" "$@" ;;
  new) [ "$2 $4" = "--lead --" ] || exit 2
       [ -e "$STUB/tasks/$5" ] && { echo "ledger: Task $5 exists." >&2; exit 1; }
       echo todo >"$STUB/tasks/$5" ;;
  show) [ -e "$STUB/ledger-down" ] && exit 1
        [ "$3" = --json ] && [ -e "$STUB/history.$2.json" ] && { cat "$STUB/history.$2.json"; exit 0; }
        [ -e "$STUB/tasks/$3.json" ] && { cat "$STUB/tasks/$3.json"; exit 0; }
        [ -e "$STUB/tasks/$3" ] || { echo '{"error": "unknown_task"}' >&2; exit 1; }
        printf '{"state":"%s","lead":"%s"}\n' "$(cat "$STUB/tasks/$3")" "$3"; exit 0 ;;
  # STUB/leads-down fails the board cos start counts the open leads from (board --json, not overlap.py's --all).
  # STUB/leads-warn adds a warning on stderr beside the board --json it prints.
  board) [ -e "$STUB/leads-warn" ] && [ "$2" = --json ] && echo 'warning: slow lock' >&2
         [ -e "$STUB/leads-down" ] && [ "$2" = --json ] && { echo '{"error": "corrupt", "message": "malformed line 3"}' >&2; exit 1; }
         [ -e "$STUB/board.${LEDGER_DIR##*/}" ] && { cat "$STUB/board.${LEDGER_DIR##*/}"; exit 0; }
         [ -e "$STUB/board-down.${LEDGER_DIR##*/}" ] && exit 1
         [ "${LEDGER_DIR##*/}" = cos-chief ] && cat "$STUB/board" 2>/dev/null || echo '{"tasks": [], "leads": 0}'; exit 0 ;;
  inbox) echo '[]'; exit 0 ;;
esac
echo "ledger $*" >>"$STUB/log"
# set state=<s> moves a plain task (tasks/<task>), whose state show prints.
if [ "$1" = set ] && [ -e "$STUB/tasks/$2" ]; then
  for kv in "$@"; do case $kv in state=*) echo "${kv#state=}" >"$STUB/tasks/$2" ;; esac; done
fi
f="$STUB/tasks/$2.json"
[ -e "$f" ] || exit 0
case "$1" in
  set) shift 2
       for kv in "$@"; do
         jq --arg k "${kv%%=*}" --arg v "${kv#*=}" '.fields[$k] = $v' "$f" >"$f.new" && mv "$f.new" "$f"
       done ;;
  say) jq --arg t "$3" '.history += [{kind: "say", seq: 99, at: "T", actor: "driver", text: $t}]' "$f" >"$f.new" &&
         mv "$f.new" "$f" ;;
esac
SH
cat >"$tmp/bin/wt-impl" <<'SH'
#!/bin/sh
echo "wt-impl $* in $PWD" >>"$STUB/log"
[ -e "$STUB/wt-down" ] && { echo "wt: fetch origin/$1 failed" >&2; exit 1; }
# STUB/wt-requires "<task> <skills>": a chief sets the task's requires= while the worktree is made.
[ -e "$STUB/wt-requires" ] && read -r t r <"$STUB/wt-requires" &&
  jq -n --arg t "$t" --arg r "$r" '{id: $t, state: "todo", lead: "", fields: {requires: $r}}' >"$STUB/tasks/$t.json"
# STUB/wt-branch: the name resolves to that branch, as wt-impl does a Linear ID.
b=$1; [ -e "$STUB/wt-branch" ] && b=$(cat "$STUB/wt-branch")
wt="$PWD/.worktrees/$b"
[ -d "$wt" ] || git worktree add -q -b "$b" "$wt" >&2 || exit 1
# As wt-impl does: a root target/, made when missing in a Cargo repo, linked into a worktree that has none.
[ -f Cargo.toml ] && mkdir -p target
[ -e target ] && [ ! -e "$wt/target" ] && [ ! -L "$wt/target" ] && ln -s "$PWD/target" "$wt/target"
# As wt-impl does: copy the root's untracked files .worktreeinclude matches when missing or older.
[ -f .worktreeinclude ] && git ls-files --others --ignored --exclude-from=.worktreeinclude | while IFS= read -r f; do
  [ -e "$wt/$f" ] && [ ! "$f" -nt "$wt/$f" ] && continue
  cp "$f" "$wt/$f"
done
echo "$wt"
SH
cat >"$tmp/bin/rex-agents" <<'SH'
#!/bin/sh
# status --all lists $STUB/workers, "<name> [<owner hash>]" lines; launch and
# resume add one owned by the calling conversation.
me=$(printf '%s' "claude-code:${CLAUDE_CODE_SESSION_ID:-}" | shasum -a 256 | cut -c 1-16)
if [ "$1" = status ]; then
  jq -Rn '{workers: [inputs | split(" ") | {name: .[0], owner: (.[1] // "")}]}' "$STUB/workers"; exit
fi
[ "$1 $2" = "resume --help" ] && { echo "  --with WORKER"; echo "  --new-session [LABEL]"; exit; }
if [ "$1 $2" = "launch --help" ]; then
  echo "  --task-file PATH"
  [ -e "$STUB/old-rex" ] || echo "  --append-system-prompt-file FILE"
  [ -e "$STUB/old-rex" ] || [ -e "$STUB/no-settings" ] || echo "  --settings JSON"
  [ -e "$STUB/old-rex" ] || [ -e "$STUB/no-config" ] || echo "  --config KEY=VALUE"
  exit
fi
# $STUB/argv gets each call whole; $STUB/log gets it without the pane cos aims it at.
echo "rex-agents $*" >>"$STUB/argv"
while [ "$1" = --session ] || [ "$1" = --block ]; do shift 2; done
echo "rex-agents $*" >>"$STUB/log"
# $STUB/config gets the CLAUDE_CONFIG_DIR each launch and resume runs with: rex-agents gives a Claude worker its
# caller's when no --env names one.
case $1 in launch|resume) echo "${CLAUDE_CONFIG_DIR:-none}" >>"$STUB/config" ;; esac
# $STUB/launch.jsonl gets each launch's argv as JSON: echo in sh turns a backslash in an argument into an escape.
[ "$1" = launch ] && jq -nc '$ARGS.positional' --args -- "$@" >>"$STUB/launch.jsonl"
if [ "$1" = resume ]; then
  echo "resume as ${CLAUDE_CODE_SESSION_ID:-}" >>"$STUB/resumed-as"
  n=$(printf '%s\n' "$@" | sed -n '/^--name$/{n;p;}')
  [ -e "$STUB/resumable" ] || { echo "rex-agents: No record for worker $n at /x/$n.json; yours: none" >&2; exit 1; }
  echo "$n $me" >>"$STUB/workers"; exit 0
fi
[ -e "$STUB/launch-down" ] && { echo "rex-agents: error: Rex is down" >&2; exit 1; }
while [ $# -gt 0 ]; do
  [ "$1" = --name ] && echo "$2 $me" >>"$STUB/workers"
  [ "$1" = --env ] && printf '%s\n' "$2" >>"$STUB/env"
  shift
done
echo '{"name": "x"}'
SH
cat >"$tmp/bin/rex" <<'SH'
#!/bin/sh
# Sessions in $STUB/rex.json: [{session_id, label, windows: [{layers: [{layout, blocks: [{block_id, label}]}]}]}].
# A pane's size is $STUB/size (columns and rows, as a client sized it), else Rex's 80x24 with no desired size.
[ "$1 $2 $3" = "--autostart=false --timeout 8s" ] || exit 2
shift 3
echo "rex $*" >>"$STUB/rex-log"
db=$STUB/rex.json
[ -e "$db" ] || echo '[]' >"$db"
case $1 in
  ls) jq '{sessions: map({session_id, label})}' "$db" ;;
  session) jq -e --arg t "$3" 'first(.[] | select(.session_id == $t or any(.windows[].layers[].blocks[]; .block_id == $t)))' "$db" && exit
    echo "Error: session target \"$3\" not found" >&2; exit 3 ;;
  block) [ "$2" = call ] || exit 2
    [ "$7" = size ] || exit 2
    [ -e "$STUB/size" ] && cat "$STUB/size" || echo '{"columns": 80, "rows": 24, "desired": []}' ;;
  api) cat >>"$STUB/rex-api" ;;
  *) exit 2 ;;
esac
SH
cat >"$tmp/bin/gh" <<'SH'
#!/bin/sh
[ $# -eq 0 ] && { echo "gh help"; exit; }
for a; do :; done
[ "$a" = tok ] && { echo "tok=${GH_TOKEN:-}"; exit; }
if [ "$1 $2" = "auth token" ]; then
  [ "$3 $4" = "--user o" ] && [ -e "$STUB/owner-login" ] && echo owner-tok
  exit
fi
if [ -e "$STUB/owner-only" ] && [ "${GH_TOKEN:-}" != owner-tok ]; then
  echo "GraphQL: Could not resolve to a Repository" >&2; exit 1
fi
pr() { printf '{"data": {"p0": {"pullRequest": {"state": "%s", "headRefOid": "a1"}}}}\n' "$1"; }
if [ "$1 $2" = "api graphql" ] && [ -e "$STUB/pr-flip" ]; then  # OPEN at the first read, MERGED after
  [ -e "$STUB/pr-flipped" ] && pr MERGED || { touch "$STUB/pr-flipped"; pr OPEN; }; exit
fi
[ "$1 $2" = "api graphql" ] && { [ -e "$STUB/pr-merged" ] && pr MERGED || pr OPEN; exit; }
[ "$1 $2" = "pr view" ] && echo OPEN  # a lead's own gh, through its shim
SH
cat >"$tmp/home/.reason/bin/reason-network" <<'SH'
#!/bin/sh
[ "$1 $2" = "who --json" ] || exit 0
# r's own conversation: live elsewhere only while TMP/elsewhere exists (Reason runs with a stripped environment).
if [ "${CLAUDE_CODE_SESSION_ID:-}" = conv-r ]; then
  [ -e "TMP/elsewhere" ] && echo '{"sessions": [{"is_me": true, "status": "active", "address": "me/far", "since": 1}]}' ||
    echo '{"sessions": []}'
  exit 0
fi
[ -e "$STUB/no-reason" ] && exit 1
# An Antigravity session is is_me only when Reason is told its agent and conversation.
if [ -n "${ANTIGRAVITY_CONVERSATION_ID:-}" ]; then
  [ "${REASON_NETWORK_AGENT:-} ${REASON_NETWORK_SESSION:-}" = "antigravity $ANTIGRAVITY_CONVERSATION_ID" ] &&
    echo '{"sessions": [{"address": "me/agy-chief", "is_me": true}]}' || echo '{"sessions": []}'
  exit 0
fi
[ "${CLAUDE_CODE_SESSION_ID:-}" = sid-b ] && me=me/second || me=me/cos-chief-home
echo "{\"sessions\": [{\"address\": \"me/other\"}, {\"address\": \"$me\", \"is_me\": true}]}"
SH
sed -i.bak "s#TMP/elsewhere#$tmp/elsewhere#" "$tmp/home/.reason/bin/reason-network" && rm "$tmp/home/.reason/bin/reason-network.bak"
chmod +x "$tmp/bin/"* "$tmp/home/.reason/bin/reason-network"
: >"$tmp/workers"
# The machine's load, as cos start reads it (os.getloadavg, os.cpu_count): 4 cores, idle, or STUB/load's 1-minute load,
# so no start depends on this machine's.
mkdir -p "$tmp/py"
cat >"$tmp/py/sitecustomize.py" <<'PY'
import os
os.cpu_count = lambda: 4
def getloadavg(stub=os.path.join(os.environ.get("STUB", ""), "load")):
    load = float(open(stub).read()) if os.path.exists(stub) else 0.0
    return load, load, load
os.getloadavg = getloadavg
PY
export PATH="$tmp/bin:$PATH" PYTHONPATH="$tmp/py" STUB="$tmp" HOME="$tmp/home" LEDGER_DIR="$tmp/state/cos-chief" XDG_STATE_HOME="$tmp/xdg" REASON_NETWORK="$tmp/home/.reason/bin/reason-network"
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
unset GIT_DIR GIT_WORK_TREE COS_LEAD_CONFIG CLAUDE_CONFIG_DIR CODEX_THREAD_ID COS_STATE XDG_STATE_HOME XDG_CONFIG_HOME
export CLAUDE_CODE_SESSION_ID=chief-conv REX_BLOCK=block:chief
# The poteto lead needs the pstack plugin in the lead's Claude Code config.
pstack="$tmp/plug ins/pstack/1.0"
mkdir -p "$pstack/skills/poteto-mode" "$pstack/docs/harness" "$HOME/.claude/plugins"
skill_line='SKILL BODY: follow the playbook.'
adapter_line='ADAPTER BODY: Task is Agent.'
printf -- '---\nname: poteto-mode\n---\n%s\n' "$skill_line" >"$pstack/skills/poteto-mode/SKILL.md"
printf '%s\n' "$adapter_line" >"$pstack/docs/harness/claude-code.md"
jq -n --arg p "$pstack" '{plugins: {"pstack@cursor-plugins": [{scope: "local", installPath: "/elsewhere"},
  {scope: "user", installPath: $p}]}}' >"$HOME/.claude/plugins/installed_plugins.json"
# The lead's old profile memory folder, which no start makes.
memory="$HOME/.local/state/cos/profiles/lead/memory"
# Every skill but the profile's skills_on is off, by the names on-claude.md lists; the claude.ai connectors are off.
psettings=$(jq -nc --arg off "$(sed -n 's/^skills_off: //p' "$root/agents/poteto/on-claude.md")" '{skillOverrides:
  (($off | split(", ") | sort | map({(.): "off"}) | add) + {how: "on", why: "on", "blast-radius": "on",
  "benchmark-checklist": "on", deslop: "on"}), enabledPlugins: {"pstack@cursor-plugins": true},
  disableClaudeAiConnectors: true}')
psettings=$(guarded "$psettings")
memory_terms >"$tmp/memory.md"

repo="$tmp/my repo"
git init -q -b main "$repo"
git -C "$repo" -c user.name=t -c user.email=t@t commit -q --allow-empty -m init
# brief_of <goal> <done> <choices> <scope>: the four sections cos start reads in a brief (cos/bin/spec.py), "-"
# leaving one out.
brief_of() {
  local names=(Goal "Done criteria" "Open choices" Scope) i=0 body
  for body in "$@"; do
    [[ $body == - ]] || printf '## %s\n%s\n\n' "${names[i]}" "$body"
    i=$((i + 1))
  done
}
# A fixture brief's Scope: text, then the files: line cos start compares with the files of the ledger's open tasks.
scope=$'This repo.\nfiles: notes.md'
# spec <line>: a brief in that shape, <line> first.
spec() { printf '%s\n\n' "$1"; brief_of "Ship it." "- It works. proof: a test." "(none)" "$scope"; }
spec 'Do the thing.' >"$tmp/brief a.md"
spec 'Do the other thing.' >"$tmp/brief b.md"
sha=cos-$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' "$root/__init__.py")
[[ $sha =~ ^cos-[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail "no cos version: $sha"

start() {
  local lead=$1; shift
  "$root/bin/cos-start" "$lead" --repo "$repo" --branch "feat-$lead" --title "Lead $lead" \
    --brief "$tmp/brief $lead.md" --done "PR green, 0 threads" "$@"
}
refuses() {
  local label=$1 want=$2 got status=0; shift 2
  rm -f "$tmp/log"
  got=$("$root/bin/cos-start" "$@" 2>&1 >/dev/null) || status=$?
  [[ $status -eq 1 ]] || fail "$label: exited $status"
  [[ $got == "$want" ]] || fail "$label: stderr '$got', want '$want'"
  [[ ! -e $tmp/log ]] || fail "$label: ran $(cat "$tmp/log")"
}
worktrees() { git -C "$repo" worktree list | wc -l | tr -d ' '; }
ok_args=(--repo "$repo" --branch feat-a --title T --brief "$tmp/brief a.md" --done D)

# Other tasks' lessons, in this ledger, a sibling one and distill's outcomes, that no lead's brief or terms may hold.
seed_ledgers() {
  mkdir -p "$LEDGER_DIR" "$tmp/state/cos-sibling" "$tmp/state/distill"
  for l in "$LEDGER_DIR" "$tmp/state/cos-sibling"; do
    jq -nc --arg r "$repo" '{v: 3, seq: 1, at: "2026-11-01T00:00:00Z", kind: "set", task: "other", fields: {repo: $r}},
      {v: 3, seq: 2, at: "2026-11-02T00:00:00Z", kind: "say", task: "other", actor: "other", text: "lesson: SENTINEL-OTHER-TASK was wrong -> right"}' >"$l/events.jsonl"
  done
  printf '%s\n' '{"v":1,"at":"2026-11-03T00:00:00Z","kind":"lesson","ledger":"cos-chief","seq":2,"task":"other","created":"2026-11-01T00:00:00Z","said":"2026-11-02T00:00:00Z","cause":"sentinel-cause"}' \
    '{"v":1,"at":"2026-11-03T00:00:00Z","kind":"pr","cause":"sentinel-cause","pr":"https://github.com/o/r/pull/9","state":"open","code":true}' >"$tmp/state/distill/outcomes.jsonl"
}
no_sentinel() { local label=$1; shift; ! grep -qF -e SENTINEL-OTHER-TASK -e sentinel-cause "$@" || fail "$label"; }

chief_tab() { jq -n --argjson extra "${1:-[]}" '
  def col: if length == 1 then {block_id: .[0].block_id}
    else {split: {direction: "vertical", ratio: 0.5, before: {block_id: .[0].block_id}, after: (.[1:] | col)}} end;
  [{session_id: "session:c", label: "core", windows: [{layers: [{blocks: ([{block_id: "block:chief", label: "shell"}] + $extra),
    layout: (if ($extra | length) == 0 then {block_id: "block:chief"}
      else {split: {direction: "horizontal", ratio: 0.67, before: {block_id: "block:chief"}, after: ($extra | col)}} end)}]}]}]' >"$tmp/rex.json"; }

me=$(printf '%s' claude-code:chief-conv | shasum -a 256 | cut -c 1-16)
playground() { # the caller's leads l0..l<n-1> side by side in one tab of cos-chief-leads, beside the chief's tab
  chief_tab
  jq --arg o "$me" --argjson n "$1" '. + [{session_id: "session:pg", label: "cos-chief-leads", windows: [{layers: [{
    blocks: [range($n) as $i | {block_id: "block:l\($i)", label: "rex-agents:\($o):l\($i)"}],
    layout: (if $n == 1 then {block_id: "block:l0", rect: [0, 0, 1, 1]} else {split: {direction: "horizontal",
      ratio: 0.5, before: {block_id: "block:l0", rect: [0, 0, 0.5, 1]}, after: {block_id: "block:l1", rect: [0.5, 0, 0.5, 1]}}} end)}]}]}]' \
    "$tmp/rex.json" >"$tmp/rex.new" && mv "$tmp/rex.new" "$tmp/rex.json"
}

addendum="$tmp/addendum.md"
sed 's#CHIEF#me/cos-chief-home#g' "$root/agents/lead-codemode.md" >"$addendum"
codemode_heading=$(head -n 1 "$addendum")
# The Code Mode terms come last but for the repo's memory, which only a terms file holds ($2 names a brief).
ends_with_addendum() {
  local want=("$addendum")
  [[ -n ${2-} ]] || want+=("$tmp/memory.md")
  [[ $(grep -cxF -- "$codemode_heading" "$1") == 1 ]] && cmp -s <(tail -n "$(cat "${want[@]}" | grep -c '^')" "$1") <(cat "${want[@]}")
}

lead_heading='## Poteto lead'

# The accounts --account picks from.
accounts() {
  mkdir -p "$HOME/.claude-work" "$HOME/.claude-spare" "$HOME/.claude-work.bak"
  echo '{}' >"$HOME/.claude-work/.claude.json"
  echo '{}' >"$HOME/.claude-work.bak/.claude.json" # a copy, which --account never takes, is no account either
  # The lead needs pstack in each config a lead runs on.
  for config in "$HOME/.claude-work" "$tmp/chief config" "$tmp/other config"; do
    mkdir -p "$config/plugins"
    cp "$HOME/.claude/plugins/installed_plugins.json" "$config/plugins/"
  done
}
# The Codex plugin the lead on a Codex harness needs, under CODEX_HOME=$tmp/codex settings, and a stub codex that
# lists $STUB/codex-plugins.json from $STUB/plugin-cwd.
codex_plugin() {
  sol_skill="$tmp/codex settings/plugins/cache/pstack-claude/pstack/0.9/skills/poteto-mode"
  mkdir -p "$sol_skill/references"
  printf 'Pstack skill.\n' >"$sol_skill/SKILL.md"
  printf 'Codex adapter.\n' >"$sol_skill/references/codex-tools.md"
  cat >"$tmp/bin/codex" <<'SH'
#!/bin/sh
[ "$*" = "plugin list --marketplace pstack-claude --json" ] || exit 2
[ "$(pwd -P)" = "$(cat "$STUB/plugin-cwd")" ] || exit 3
cat "$STUB/codex-plugins.json"
SH
  chmod +x "$tmp/bin/codex"
}
