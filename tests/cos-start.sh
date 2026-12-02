#!/usr/bin/env bash
set -euo pipefail
unset LEDGER_DIR LEDGER_AS
PATH=$(printf '%s\n' "$PATH" | tr : '\n' | grep -v '/cos/shims$' | paste -sd : -)

root=$(cd "$(dirname "$0")/../cos" && pwd)
# A Claude lead's terms: its harness preface, lead.md under its parent's address, then the lead profile's terms (PROFILE.md,
# its Claude overlay, LEAD.md), the files it inlines and, last, its repo's memory, read-only: the test repo has no
# origin until the recover tests add one (mem_key), so its chief's folder is cos-<main checkout dir>, which no chief
# has made. In its settings Claude Code's own memory off and every edit under the state root's memory folders denied,
# cos's merge guard and, on SessionStart, cos terms, which compares the terms it would render now with COS_TERMS, the
# terms file's digest.
memory_terms() {
  printf '\n## Repo memory\n\nThis repo'"'"'s memory is in `%s`, read-only to you.\n\nMEMORY.md is empty.\n' \
    "$HOME/.local/state/cos/memory/${mem_key:-cos-myrepo}"
}
lead_terms() {
  cat "$root/agents/harness/claude-code.md"; echo; sed "s#CHIEF#$1#g" "$root/agents/lead.md"
  local f fill=(-e "s#CHIEF#$1#g" -e "s#PLUGIN#$pstack#g")
  for f in PROFILE.md on-claude.md; do sed -e '1,/^---$/d' "${fill[@]}" "$root/agents/profiles/lead/$f"; done
  sed "${fill[@]}" "$root/agents/profiles/lead/LEAD.md"
  awk 'FNR == 1 { print "" } 1' "$pstack/skills/poteto-mode/SKILL.md" "$pstack/docs/harness/claude-code.md"
  memory_terms
}
guarded() { jq -c --arg s "$HOME/.local/state/cos" '. + {autoMemoryEnabled: false,
  permissions: {deny: ["Edit(/\($s)/memory/**)", "Edit(/\($s)/profiles/*/memory/**)"]}} |
  .hooks.PreToolUse += [{matcher: "Bash", hooks: [{type: "command", command: "cos claim-hook --harness claude-code || true"}]}] |
  .hooks.SessionStart += [{hooks: [{type: "command", command: "cos terms --hook || true", timeout: 30}]}]' <<<"$1"; }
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
  new) [ "$2 $4" = "--lead --" ] || exit 2
       [ -e "$STUB/tasks/$5" ] && { echo "ledger: Task $5 exists." >&2; exit 1; }
       echo todo >"$STUB/tasks/$5" ;;
  show) [ -e "$STUB/ledger-down" ] && exit 1
        [ -e "$STUB/tasks/$3.json" ] && { cat "$STUB/tasks/$3.json"; exit 0; }
        [ -e "$STUB/tasks/$3" ] || { echo '{"error": "unknown_task"}' >&2; exit 1; }
        printf '{"state":"%s"}\n' "$(cat "$STUB/tasks/$3")"; exit 0 ;;
  board) [ -e "$STUB/board.${LEDGER_DIR##*/}" ] && { cat "$STUB/board.${LEDGER_DIR##*/}"; exit 0; }
         [ -e "$STUB/board-down.${LEDGER_DIR##*/}" ] && exit 1
         [ "${LEDGER_DIR##*/}" = cos-chief ] && cat "$STUB/board" 2>/dev/null || echo '{"tasks": []}'; exit 0 ;;
  inbox) echo '[]'; exit 0 ;;
esac
echo "ledger $*" >>"$STUB/log"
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
# STUB/wt-branch: the name resolves to that branch, as wt-impl does a Linear ID.
b=$1; [ -e "$STUB/wt-branch" ] && b=$(cat "$STUB/wt-branch")
wt="$PWD/.worktrees/$b"
[ -d "$wt" ] || git worktree add -q -b "$b" "$wt" >&2 || exit 1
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
if [ "$1 $2" = "pr view" ] && [ -e "$STUB/pr-flip" ]; then  # OPEN at the first read, MERGED after
  [ -e "$STUB/pr-flipped" ] && echo MERGED || { touch "$STUB/pr-flipped"; echo OPEN; }; exit
fi
[ "$1 $2" = "pr view" ] && { [ -e "$STUB/pr-merged" ] && echo MERGED || echo OPEN; }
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
export PATH="$tmp/bin:$PATH" STUB="$tmp" HOME="$tmp/home" LEDGER_DIR="$tmp/state/cos-chief" XDG_STATE_HOME="$tmp/xdg" REASON_NETWORK="$tmp/home/.reason/bin/reason-network"
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
unset GIT_DIR GIT_WORK_TREE COS_LEAD_CONFIG CLAUDE_CONFIG_DIR CODEX_THREAD_ID COS_STATE XDG_STATE_HOME XDG_CONFIG_HOME
export CLAUDE_CODE_SESSION_ID=chief-conv REX_BLOCK=block:chief
# The lead profile, every start's default, needs the pstack plugin in the lead's Claude Code config.
pstack="$tmp/plug ins/pstack/1.0"
mkdir -p "$pstack/skills/poteto-mode" "$pstack/docs/harness" "$HOME/.claude/plugins"
skill_line='SKILL BODY: follow the playbook.'
adapter_line='ADAPTER BODY: Task is Agent.'
printf -- '---\nname: poteto-mode\n---\n%s\n' "$skill_line" >"$pstack/skills/poteto-mode/SKILL.md"
printf '%s\n' "$adapter_line" >"$pstack/docs/harness/claude-code.md"
jq -n --arg p "$pstack" '{plugins: {"pstack@cursor-plugins": [{scope: "local", installPath: "/elsewhere"},
  {scope: "user", installPath: $p}]}}' >"$HOME/.claude/plugins/installed_plugins.json"
# The lead profile's memory folder from before, which no start makes now.
memory="$HOME/.local/state/cos/profiles/lead/memory"
psettings="{\"skillOverrides\":{\"how\":\"on\",\"why\":\"on\",\"blast-radius\":\"on\",\"benchmark-checklist\":\"on\"},\"enabledPlugins\":{\"pstack@cursor-plugins\":true}}"
psettings=$(guarded "$psettings")
memory_terms >"$tmp/memory.md"

repo="$tmp/my repo"
git init -q -b main "$repo"
git -C "$repo" -c user.name=t -c user.email=t@t commit -q --allow-empty -m init
printf 'Do the thing.\n' >"$tmp/brief a.md"
printf 'Do the other thing.\n' >"$tmp/brief b.md"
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
for bad in bad_name Upper -dash; do
  refuses "bad name $bad" "cos-start: lead name must be 1-64 lowercase letters, digits and hyphens: '$bad'" "$bad" "${ok_args[@]}"
done
printf '%s\n' '{"id":"req-7","state":"todo","lead":null,"fields":{"kind":"request","from":"human","text":"T"}}' >"$tmp/tasks/req-7.json"
refuses "a request" "cos-start: req-7 is a request: start a task for it, then ledger set <task> request=req-7" req-7 "${ok_args[@]}"
rm "$tmp/tasks/req-7.json"
touch "$tmp/ledger-down"
refuses "ledger down" "cos-start: ledger show a failed" a "${ok_args[@]}"
rm "$tmp/ledger-down"
refuses "no brief" "cos-start: no brief file: $tmp/nope.md" a --repo "$repo" --branch feat-a --title T --brief "$tmp/nope.md" --done D
for bad in list rm done prune; do
  refuses "branch $bad" "cos-start: branch name is a wt-impl subcommand: $bad" a --repo "$repo" --branch "$bad" --title T --brief "$tmp/brief a.md" --done D
done
printf 'my notes\n' >"$tmp/brief a.terms.md"
refuses "foreign terms file" "cos-start: $tmp/brief a.terms.md exists without the lead terms: move it" a "${ok_args[@]}"
rm "$tmp/brief a.terms.md"
refuses "not a repo" "cos-start: not a git repo: $tmp/home" a --repo "$tmp/home" --branch feat-a --title T --brief "$tmp/brief a.md" --done D
usage=$("$root/bin/cos-start" --help) || fail "--help: exited $?"
[[ $usage == "usage: cos start <lead> --repo "* ]] || fail "--help: got '$usage'"
[[ $("$root/bin/cos-start" -h) == "$usage" ]] || fail "-h: not the usage"
status=0
got=$("$root/bin/cos-start" 2>&1) || status=$?
[[ $status -eq 2 && $got == "$usage" ]] || fail "no args: exited $status with '$got'"
refuses "missing done" "cos-start: $usage" a --repo "$repo" --branch feat-a --title T --brief "$tmp/brief a.md"
LEDGER_DIR="" refuses "no ledger" "cos-start: LEDGER_DIR is not set" a "${ok_args[@]}"
[[ -z $(ls "$tmp/tasks") && $(worktrees) == 1 ]] || fail "refusals changed state"

mkdir -p "$LEDGER_DIR" "$tmp/state/cos-sibling" "$tmp/state/distill"
for l in "$LEDGER_DIR" "$tmp/state/cos-sibling"; do
  jq -nc --arg r "$repo" '{v: 3, seq: 1, at: "2026-11-01T00:00:00Z", kind: "set", task: "other", fields: {repo: $r}},
    {v: 3, seq: 2, at: "2026-11-02T00:00:00Z", kind: "say", task: "other", actor: "other", text: "lesson: SENTINEL-OTHER-TASK was wrong -> right"}' >"$l/events.jsonl"
done
printf '%s\n' '{"v":1,"at":"2026-11-03T00:00:00Z","kind":"lesson","ledger":"cos-chief","seq":2,"task":"other","created":"2026-11-01T00:00:00Z","said":"2026-11-02T00:00:00Z","cause":"sentinel-cause"}' \
  '{"v":1,"at":"2026-11-03T00:00:00Z","kind":"pr","cause":"sentinel-cause","pr":"https://github.com/o/r/pull/9","state":"open","code":true}' >"$tmp/state/distill/outcomes.jsonl"
no_sentinel() { local label=$1; shift; ! grep -qF -e SENTINEL-OTHER-TASK -e sentinel-cause "$@" || fail "$label"; }

jq -n '{tasks: [range(1; 3) as $n | {id: "w\($n)", lead: "w\($n)", state: "review",
  fields: {pr: "https://github.com/o/r/pull/\($n)"}}]}' >"$tmp/board"
# Two stalled PRs, as their PR objects last read them.
jq -n '{rows: [range(1; 3) as $n | {service_name: "PR", service_key: "https://github.com/o/r/pull/\($n)", key: "last",
  value_utf8: ({state: "OPEN", number: $n, title: "PR \($n)", url: "https://github.com/o/r/pull/\($n)",
  sha: ("\($n)" * 40), review: "REVIEW_REQUIRED", ready: false, flags: [], updated_at: "2026-01-01T00:00:00Z",
  checks: {rollup: "SUCCESS", pass: 1, failed: [], pending: []}, read_at: "2026-01-01T00:00:00Z"} | tojson)}]}' \
  >"$tmp/query.json"
held() { local s; s=$(printf '%q ' "$root/bin/cos-start" "$@")
  printf '%s\n%s' "cos-start: 2 PRs wait on the human (COS_QUEUE_MAX=2): https://github.com/o/r/pull/1 https://github.com/o/r/pull/2" \
    "cos-start: hold a until one merges or closes, then rerun: ${s% }"; }
COS_QUEUE_MAX=2 refuses "queue full" "$(held a "${ok_args[@]}")" a "${ok_args[@]}"
COS_QUEUE_MAX=2 refuses "queue full, dry run" "$(held a "${ok_args[@]}" --dry-run)" a "${ok_args[@]}" --dry-run
[[ -z $(ls "$tmp/tasks") && $(worktrees) == 1 ]] || fail "queue full: changed state"
COS_QUEUE_MAX=0 refuses "bad cap" "cos-start: COS_QUEUE_MAX must be a whole number from 1: '0'" a "${ok_args[@]}"
COS_QUEUE_MAX=3 "$root/bin/cos-start" a "${ok_args[@]}" --dry-run >/dev/null 2>"$tmp/err" || fail "under the cap: $(cat "$tmp/err")"
rm "$tmp/query.json"
rm "$tmp/board"

# A branch is one lead's: an open task in any ledger of this repo (another chief's included) that holds it refuses
# the start, by name; an ended task, another repo's, and this task itself (a rerun) do not.
holds() { jq -n --arg id "$1" --arg s "$2" --arg r "$3" --arg b "$4" '{tasks: [{id: $id, lead: $id, state: $s, fields: {repo: $r, branch: $b}}]}'; }
holds b active "$repo" feat-a >"$tmp/board.cos-sibling"
refuses "branch held in another ledger" \
  "cos-start: branch feat-a of $repo is held by open task b in ledger $tmp/state/cos-sibling: two leads would share one worktree; pick another branch, or end b first" \
  a "${ok_args[@]}"
[[ -z $(ls "$tmp/tasks") && $(worktrees) == 1 ]] || fail "branch held: changed state"
touch "$tmp/board-down.cos-sibling"
rm "$tmp/board.cos-sibling"
refuses "a ledger unread" \
  "cos-start: a ledger's board cannot be read, so whether another task holds branch feat-a of $repo is unknown: $tmp/state/cos-sibling" \
  a "${ok_args[@]}"
rm "$tmp/board-down.cos-sibling"
for free in "b done $repo feat-a" "b active $tmp/elsewhere feat-a" "b active $repo feat-b"; do
  read -r id s r b <<<"$free"
  holds "$id" "$s" "$r" "$b" >"$tmp/board.cos-sibling"
  "$root/bin/cos-start" a "${ok_args[@]}" --dry-run >/dev/null 2>"$tmp/err" || fail "free branch ($free): $(cat "$tmp/err")"
done
# One repo by any path: a task that named the checkout holds the branch for a start from a folder in it.
mkdir "$repo/sub"
holds b active "$repo" feat-a >"$tmp/board.cos-sibling"
refuses "branch held, repo named by a folder in it" \
  "cos-start: branch feat-a of $repo/sub is held by open task b in ledger $tmp/state/cos-sibling: two leads would share one worktree; pick another branch, or end b first" \
  a --repo "$repo/sub" --branch feat-a --title T --brief "$tmp/brief a.md" --done D
rmdir "$repo/sub"
# A crash in the check is no holder.
echo '{"tasks": [1]}' >"$tmp/board.cos-sibling"
got=$("$root/bin/cos-start" a "${ok_args[@]}" --dry-run 2>&1 >/dev/null) && fail "a crashed check: started"
[[ $(tail -n 1 <<<"$got") == "cos-start: cannot check whether another task holds branch feat-a of $repo: effects.py holder failed" ]] ||
  fail "a crashed check: '$got'"
# The branch wt-impl resolves the name to must be free too.
holds b active "$repo" lin-1-thing >"$tmp/board.cos-sibling"
echo lin-1-thing >"$tmp/wt-branch"
printf 'Resolve the name.\n' >"$tmp/brief c.md"
got=$(start c 2>&1 >/dev/null) && fail "resolved branch held: started"
[[ $got == *"cos-start: branch lin-1-thing of $repo is held by open task b in ledger $tmp/state/cos-sibling"* ]] ||
  fail "resolved branch held: '$got'"
! grep -q '^ledger set c ' "$tmp/log" || fail "resolved branch held: recorded $(cat "$tmp/log")"
git -C "$repo" worktree remove "$repo/.worktrees/lin-1-thing"
git -C "$repo" branch -qD lin-1-thing
rm -f "$tmp/wt-branch" "$tmp/tasks/c" "$tmp/tasks/c.json" "$tmp/log" "$tmp/brief c.md"
rm "$tmp/board.cos-sibling"
holds a active "$repo" feat-a >"$tmp/board.cos-chief"
"$root/bin/cos-start" a "${ok_args[@]}" --dry-run >/dev/null 2>"$tmp/err" || fail "its own task holds the branch: $(cat "$tmp/err")"
rm "$tmp/board.cos-chief"

chief_tab() { jq -n --argjson extra "${1:-[]}" '
  def col: if length == 1 then {block_id: .[0].block_id}
    else {split: {direction: "vertical", ratio: 0.5, before: {block_id: .[0].block_id}, after: (.[1:] | col)}} end;
  [{session_id: "session:c", label: "core", windows: [{layers: [{blocks: ([{block_id: "block:chief", label: "shell"}] + $extra),
    layout: (if ($extra | length) == 0 then {block_id: "block:chief"}
      else {split: {direction: "horizontal", ratio: 0.67, before: {block_id: "block:chief"}, after: ($extra | col)}} end)}]}]}]' >"$tmp/rex.json"; }
chief_tab

touch "$tmp/launch-down"
rm -f "$tmp/log"
status=0
err=$(start a 2>&1 >/dev/null) || status=$?
[[ $status -eq 1 ]] || fail "launch down: exited $status"
[[ $err == "cos-start: launch failed: rex-agents: error: Rex is down"* ]] || fail "launch down: stderr '$err'"
[[ $err == *"cos-start: command: python3 "*"/leadpane.py rex-agents launch "* ]] || fail "launch down: no command in '$err'"
[[ $err == *"cos-start: rerun: $root/bin/cos-start a --repo "* ]] || fail "launch down: no rerun in '$err'"
err=$(COS_INVOKED_AS="cos start" start a 2>&1 >/dev/null) && fail "launch down via cos start: exited 0"
[[ $err == *"cos-start: rerun: cos start a --repo "* ]] || fail "launch down via cos start: no rerun in '$err'"
grep -qxF 'ledger say a start failed: launch: rex-agents: error: Rex is down' "$tmp/log" ||
  fail "launch down: not on the task: $(cat "$tmp/log")"
[[ $(cat "$tmp/tasks/a") == todo ]] || fail "launch down: task is $(cat "$tmp/tasks/a")"

rm "$tmp/launch-down" "$tmp/log"
out=$(start a) || fail "rerun: exited $?"
wt="$repo/.worktrees/feat-a"
[[ $(tail -n 1 <<<"$out") == "cos-start: started a in $wt" ]] || fail "rerun: got '$out'"
[[ $(cat "$tmp/log") == "wt-impl feat-a in $repo
ledger set a repo=$repo branch=feat-a worktree=$wt account=default brief=$tmp/brief a.md done=PR green, 0 threads sha=$sha profile=lead harness=claude:opus:medium model=claude-opus-5-5 effort=medium owner=claude-code:chief-conv parent=me/cos-chief-home mode=
rex-agents launch --new-session cos-chief-leads --name a --cwd $wt --model claude-opus-5-5 --effort medium --permission-mode bypassPermissions --task-file $tmp/brief a.md --append-system-prompt-file $tmp/brief a.terms.md --env COS_TERMS=$(digest "$tmp/brief a.terms.md") --env LEDGER_DIR=$LEDGER_DIR --env LEDGER_AS=a --env PATH=$root/shims:$PATH --env COS_ROLE=lead --env COS_PROFILE=lead --settings $psettings --disallowed-tools Artifact Workflow ScheduleWakeup AskUserQuestion SendFeedback" ]] ||
  fail "rerun: ran '$(cat "$tmp/log")'"
# No playground yet: the lead opens a new one, cos-chief-leads, not the parent's tab.
[[ $(tail -n 1 "$tmp/argv") == "rex-agents launch --new-session cos-chief-leads --name a "*" SendFeedback" ]] ||
  fail "rerun: not in a new playground: $(tail -n 1 "$tmp/argv")"
[[ $(worktrees) == 2 && $(cut -d " " -f 1 "$tmp/workers") == a && $(ls "$tmp/tasks") == a ]] ||
  fail "rerun: $(worktrees) worktrees, workers '$(cat "$tmp/workers")', tasks '$(ls "$tmp/tasks")'"
no_sentinel "lessons: another task's lesson in a fresh lead's terms or brief" "$tmp/brief a.md" "$tmp/brief a.terms.md"
cmp -s "$tmp/brief a.terms.md" <(lead_terms me/cos-chief-home) ||
  fail "rerun: terms file $(cat "$tmp/brief a.terms.md")"
cmp -s "$tmp/brief a.md" <(printf 'Do the thing.\n') || fail "rerun: brief $(cat "$tmp/brief a.md")"
[[ ! -e $LEDGER_DIR/chief-address.json && ! -e $LEDGER_DIR/chief.lock ]] || fail "start: wrote a chief record"

lead_path=$(sed -n 's/^PATH=//p' "$tmp/env" | tail -n 1)
[[ -n $lead_path ]] || fail "lead git: no PATH in the launch: $(cat "$tmp/env")"
sib="$repo/.worktrees/sib"
git -C "$repo" worktree add -q -b sib "$sib"
echo work >"$sib/f"
git -C "$sib" add f
git -C "$sib" -c user.name=t -c user.email=t@t stash push -q -m sibling
for args in "stash" "stash pop" "-C ../sib stash drop" "-c core.pager=cat stash clear" "--no-pager stash push" "--shallow-file x stash pop"; do
  read -ra argv_ <<<"$args"
  status=0
  err=$(cd "$wt" && PATH=$lead_path git "${argv_[@]}" 2>&1) || status=$?
  [[ $status -eq 1 && $err == "git: cos leads may not run git stash"* ]] || fail "lead git $args: exited $status: $err"
done
[[ $(git -C "$repo" stash list) == "stash@{0}: On sib: sibling" && ! -e $sib/f && ! -e $wt/f ]] ||
  fail "lead git: the sibling's stash changed: $(git -C "$repo" stash list)"
[[ $(cd "$wt" && PATH=$lead_path git -C "$sib" --no-pager log -1 --format=%s) == init ]] || fail "lead git: log failed"
git -C "$repo" worktree remove "$sib"
mkdir "$tmp/cwd-git"
printf '#!/bin/sh\necho cwd git\n' >"$tmp/cwd-git/git"
chmod +x "$tmp/cwd-git/git"
[[ $(cd "$tmp/cwd-git" && PATH="$root/shims:" git version 2>&1) == "cwd git" ]] || fail "lead git: lost an empty PATH component"
status=0
err=$(cd "$tmp/cwd-git" && PATH="$root/shims" git version 2>&1) || status=$?
[[ $status -eq 127 && $err == "git: no git on PATH after $root/shims" ]] || fail "lead git: shim-only PATH exited $status: $err"
printf '#!/bin/sh\necho "next git $*"\n' >"$tmp/cwd-git/git"
[[ $(PATH="$root/shims:$tmp/cwd-git" git --help stash 2>&1) == "next git --help stash" ]] || fail "lead git: --help stash refused"

touch "$tmp/owner-only" "$tmp/owner-login"
lead_gh() { (cd "$wt" && PATH=$lead_path gh pr view 1 2>&1); }
status=0; out=$(lead_gh) || status=$?
[[ $status -ne 0 ]] || fail "lead gh: read the owner's repo with no origin: $out"
git -C "$wt" remote add origin git@github.com:o/r.git
[[ $(lead_gh) == OPEN ]] || fail "lead gh: not run as the origin's owner: $(lead_gh)"
lead_tok() { (cd "$wt" && PATH=$lead_path "$@" tok 2>&1); }
for args in "-R x/y" "--repo x/y" "--repo=x/y" "-Rx/y" "pr view 1 -R x/y"; do
  read -ra argv_ <<<"$args"
  [[ $(lead_tok gh "${argv_[@]}") == tok= ]] || fail "lead gh $args: $(lead_tok gh "${argv_[@]}")"
done
[[ $(lead_tok env GH_REPO=x/y gh) == tok= ]] || fail "lead gh: GH_REPO=x/y ran as origin's owner"
[[ $(lead_tok gh -R o/z) == tok=owner-tok ]] || fail "lead gh -R o/z: $(lead_tok gh -R o/z)"
[[ $(cd "$wt" && PATH=$lead_path gh 2>&1) == "gh help" ]] || fail "lead gh: bare gh did not reach gh"
[[ $(lead_tok gh auth status) == tok= ]] || fail "lead gh auth: $(lead_tok gh auth status)"
[[ $(lead_tok env GH_TOKEN=mine gh) == tok=mine ]] || fail "lead gh: replaced the caller's GH_TOKEN"
[[ $(lead_tok env GITHUB_TOKEN=mine gh) == tok= ]] || fail "lead gh: overrode the caller's GITHUB_TOKEN"
[[ $(lead_tok "$root/bin/cos-gh" https://github.com/x/y) == tok= ]] || fail "lead cos-gh: rerouted to origin's owner"
[[ $(lead_tok "$root/bin/cos-gh" https://github.com/o/y) == tok=owner-tok ]] || fail "lead cos-gh: lost the owner's token"
git -C "$wt" remote remove origin
rm "$tmp/owner-only" "$tmp/owner-login"

rm -f "$tmp/log"
[[ $(start a) == "cos-start: a already has a live worker" ]] || fail "live worker: wrong output"
[[ ! -e $tmp/log ]] || fail "live worker: ran $(cat "$tmp/log")"
echo "a $(printf '%s' claude-code:other-chief | shasum -a 256 | cut -c 1-16)" >"$tmp/workers"
refuses "another conversation's worker" "cos-start: a live worker named a belongs to another conversation: choose another lead name" a "${ok_args[@]}"
: >"$tmp/workers"
echo active >"$tmp/tasks/a"
refuses "no worker" "cos-start: task a is active with no live worker: cos start --recover a" a "${ok_args[@]}"

export COS_LEAD_CONFIG="$tmp/work config"
mkdir -p "$COS_LEAD_CONFIG/plugins"
cp "$HOME/.claude/plugins/installed_plugins.json" "$COS_LEAD_CONFIG/plugins/"
rm -f "$tmp/log" "$tmp/rex-log"
: >"$tmp/ingress.log"
dry=$(CLAUDE_CODE_SESSION_ID=sid-b REX_BLOCK=block:gone start b --dry-run) || fail "dry run: exited $?"
[[ ! -e $tmp/log && ! -e $tmp/rex-log && ! -e $tmp/tasks/b && $(worktrees) == 2 ]] || fail "dry run: changed state"
cmp -s "$tmp/brief b.md" <(printf 'Do the other thing.\n') || fail "dry run: changed the brief"
[[ ! -e "$tmp/brief b.terms.md" ]] || fail "dry run: wrote the terms file"
[[ ! -s $tmp/ingress.log ]] || fail "dry run: sent $(cat "$tmp/ingress.log")"
out=$(CLAUDE_CODE_SESSION_ID=sid-b REX_BLOCK=block:gone start b) || fail "start b: exited $?"
[[ ! -s $tmp/ingress.log ]] || fail "start b: sent $(cat "$tmp/ingress.log")"
grep -qF -- "owner=claude-code:sid-b parent=me/second" "$tmp/log" ||
  fail "start b: the second parent not recorded: $(cat "$tmp/log")"
cmp -s "$tmp/brief b.terms.md" <(lead_terms me/second) ||
  fail "start b: CHIEF is not its parent's address: $(head -c 300 "$tmp/brief b.terms.md")"
[[ $dry == "$(sed '$d' <<<"$out")" ]] || fail "dry run printed
$dry
but the start ran
$out"
# The dry run digests the terms it would write: the start's file.
grep -qF -- "--append-system-prompt-file $(printf '%q' "$tmp/brief b.terms.md") --env COS_TERMS=$(digest "$tmp/brief b.terms.md") --env" <<<"$dry" ||
  fail "dry run: no system prompt file or its digest in $dry"
[[ $(grep -c "^" <<<"$dry") == 5 ]] || fail "dry run: want 5 commands (task, worktree, fields, terms, launch), got $dry"
[[ $(tail -n 1 "$tmp/argv") == "rex-agents launch --new-session cos-chief-leads --name b "* ]] ||
  fail "second parent: not a tab of cos-chief-leads: $(tail -n 1 "$tmp/argv")"
grep -qv -e '^ls ' <(sed 's/^rex //' "$tmp/rex-log") && fail "second parent: changed Rex: $(cat "$tmp/rex-log")"
grep -qF -- "--env COS_PROFILE=lead --env CLAUDE_CONFIG_DIR=$tmp/work config --settings $psettings --disallowed-tools" "$tmp/log" ||
  fail "COS_LEAD_CONFIG: $(cat "$tmp/log")"
grep -qF -- "worktree=$repo/.worktrees/feat-b account=$tmp/work config brief=" "$tmp/log" ||
  fail "COS_LEAD_CONFIG: not the task's account: $(cat "$tmp/log")"

# --account <name> runs the lead on ~/.claude-<name>, an account while its .claude.json exists, over COS_LEAD_CONFIG and
# the caller's CLAUDE_CONFIG_DIR; --account default on no config dir at all; with neither, the caller's. The task records it.
mkdir -p "$HOME/.claude-work" "$HOME/.claude-spare" "$HOME/.claude-work.bak"
echo '{}' >"$HOME/.claude-work/.claude.json"
echo '{}' >"$HOME/.claude-work.bak/.claude.json" # a copy, which --account never takes, is no account either
# The lead profile needs pstack in each config a lead runs on.
for config in "$HOME/.claude-work" "$tmp/chief config"; do
  mkdir -p "$config/plugins"
  cp "$HOME/.claude/plugins/installed_plugins.json" "$config/plugins/"
done
printf 'Use an account.\n' >"$tmp/brief acct.md"
acct_args=(acct --repo "$repo" --branch feat-acct --title "Lead acct" --brief "$tmp/brief acct.md" --done D)
for bad in nope spare; do
  refuses "account $bad" "cos-start: no account '$bad': no $HOME/.claude-$bad/.claude.json; accounts: default, work" \
    "${acct_args[@]}" --account "$bad"
done
refuses "account Work" "cos-start: --account takes default or an account name, [a-z0-9][a-z0-9_-]*: 'Work'" \
  "${acct_args[@]}" --account Work
[[ ! -e $tmp/tasks/acct ]] && ! git -C "$repo" rev-parse -q --verify feat-acct >/dev/null || fail "account refusals: changed state"
rm -f "$tmp/log" "$tmp/config"
CLAUDE_CONFIG_DIR="$tmp/chief config" start acct --account work >/dev/null || fail "--account work: exited $?"
grep -qF -- "worktree=$repo/.worktrees/feat-acct account=$HOME/.claude-work brief=" "$tmp/log" ||
  fail "--account work: not recorded: $(cat "$tmp/log")"
grep -qF -- "--env COS_PROFILE=lead --env CLAUDE_CONFIG_DIR=$HOME/.claude-work --settings $psettings --disallowed-tools" "$tmp/log" ||
  fail "--account work: launch $(cat "$tmp/log")"
printf 'Use the default account.\n' >"$tmp/brief acct2.md"
rm -f "$tmp/log" "$tmp/config"
CLAUDE_CONFIG_DIR="$tmp/chief config" start acct2 --account default >/dev/null || fail "--account default: exited $?"
grep -qF -- "worktree=$repo/.worktrees/feat-acct2 account=default brief=" "$tmp/log" ||
  fail "--account default: not recorded: $(cat "$tmp/log")"
! grep -q CLAUDE_CONFIG_DIR "$tmp/log" && [[ $(cat "$tmp/config") == none ]] ||
  fail "--account default: launched with a config dir: $(cat "$tmp/log" "$tmp/config")"
printf "Use the caller's account.\n" >"$tmp/brief acct3.md"
rm -f "$tmp/log"
(unset COS_LEAD_CONFIG; CLAUDE_CONFIG_DIR="$tmp/chief config" start acct3 >/dev/null) || fail "caller's account: exited $?"
grep -qF -- "worktree=$repo/.worktrees/feat-acct3 account=$tmp/chief config brief=" "$tmp/log" &&
  grep -qF -- "--env COS_PROFILE=lead --env CLAUDE_CONFIG_DIR=$tmp/chief config --settings $psettings --disallowed-tools" "$tmp/log" ||
  fail "caller's account: $(cat "$tmp/log")"

# An agy chief: its conversation is the owner, and Reason finds its address as an antigravity session.
printf 'Do g.\n' >"$tmp/brief g.md"
rm -f "$tmp/log"
env -u CLAUDE_CODE_SESSION_ID ANTIGRAVITY_CONVERSATION_ID=agy-1 "$root/bin/cos-start" g --repo "$repo" --branch feat-g \
  --title "Lead g" --brief "$tmp/brief g.md" --done "PR green, 0 threads" >/dev/null || fail "agy chief: exited $?"
grep -qF -- "owner=antigravity:agy-1 parent=me/agy-chief" "$tmp/log" || fail "agy chief: fields $(cat "$tmp/log")"
cmp -s "$tmp/brief g.terms.md" <(lead_terms me/agy-chief) ||
  fail "agy chief: CHIEF is not its address: $(head -c 300 "$tmp/brief g.terms.md")"

printf 'Do s2.\n' >"$tmp/brief s2.md"
touch "$tmp/launch-down"
start s2 >/dev/null 2>&1 && fail "rerun parent: the launch did not fail"
rm "$tmp/launch-down"
CLAUDE_CODE_SESSION_ID=sid-b start s2 >/dev/null || fail "rerun parent: exited $?"
cmp -s "$tmp/brief s2.terms.md" <(lead_terms me/second) ||
  fail "rerun parent: CHIEF is not the new parent's: $(head -c 300 "$tmp/brief s2.terms.md")"
touch "$STUB/old-rex" "$tmp/launch-down"
printf 'Do s3.\n' >"$tmp/brief s3.md"
start s3 >/dev/null 2>&1 && fail "old rex rerun parent: the launch did not fail"
rm "$tmp/launch-down"
CLAUDE_CODE_SESSION_ID=sid-b start s3 >/dev/null 2>&1 || fail "old rex rerun parent: exited $?"
rm "$STUB/old-rex"
grep -qF '`me/second`' "$tmp/brief s3.md" && ! grep -qF '`me/cos-chief-home`' "$tmp/brief s3.md" ||
  fail "old rex rerun parent: the brief's terms keep the old parent: $(grep -F 'Reason address' "$tmp/brief s3.md")"
[[ $(grep -cF -- "${marker:-Your parent, the session}" "$tmp/brief s3.md") == 1 ]] ||
  fail "old rex rerun parent: the terms are in the brief more than once"
# Leads open in the playground, cos-chief-leads, never the parent's tab: --with a lead in the first of its tabs
# with room, else a new tab of it. tests/test_leadpane.py has the grid rule at two window sizes.
me=$(printf '%s' claude-code:chief-conv | shasum -a 256 | cut -c 1-16)
playground() { # the caller's leads l0..l<n-1> side by side in one tab of cos-chief-leads, beside the chief's tab
  chief_tab
  jq --arg o "$me" --argjson n "$1" '. + [{session_id: "session:pg", label: "cos-chief-leads", windows: [{layers: [{
    blocks: [range($n) as $i | {block_id: "block:l\($i)", label: "rex-agents:\($o):l\($i)"}],
    layout: (if $n == 1 then {block_id: "block:l0", rect: [0, 0, 1, 1]} else {split: {direction: "horizontal",
      ratio: 0.5, before: {block_id: "block:l0", rect: [0, 0, 0.5, 1]}, after: {block_id: "block:l1", rect: [0.5, 0, 0.5, 1]}}} end)}]}]}]' \
    "$tmp/rex.json" >"$tmp/rex.new" && mv "$tmp/rex.new" "$tmp/rex.json"
}
placed() { # lead, then the placement its launch must get
  printf 'Do %s.\n' "$1" >"$tmp/brief $1.md"
  start "$1" >/dev/null || fail "placement $1: exited $?"
  [[ $(tail -n 1 "$tmp/argv") == "rex-agents launch $2 --name $1 "* ]] || fail "placement $1: $(tail -n 1 "$tmp/argv")"
}
echo '{"columns": 281, "rows": 71, "desired": [{"columns": 281, "rows": 71}]}' >"$tmp/size"
chief_tab "$(jq -nc --arg o "$me" '[{block_id: "block:w0", label: "rex-agents:\($o):w0"}]')"
placed p3 "--new-session cos-chief-leads"  # the chief's tab has room, and takes no lead
playground 1
placed p4 "--with l0"
playground 2
rm -f "$tmp/rex-api"
placed p5 "--with l0"
[[ ! -e $tmp/rex-api ]] || fail "placement p5: an even tab resized: $(cat "$tmp/rex-api")"
echo '{"columns": 139, "rows": 40, "desired": [{"columns": 139, "rows": 40}]}' >"$tmp/size"
placed p6 "--new-session cos-chief-leads"  # a third lead would stack two rows of 19 in 40
echo '{"columns": 120, "rows": 40, "desired": [{"columns": 120, "rows": 40}]}' >"$tmp/size"
playground 1
placed p7 "--new-session cos-chief-leads"  # 120 columns hold one lead
rm "$tmp/size"
playground 1
placed p8 "--new-session cos-chief-leads"  # no client has sized the playground
jq '(.[] | select(.label == "cos-chief-leads") | .windows[0].layers[0].blocks[0].label) = "shell"' "$tmp/rex.json" >"$tmp/rex.new" &&
  mv "$tmp/rex.new" "$tmp/rex.json"
echo '{"columns": 281, "rows": 71, "desired": [{"columns": 281, "rows": 71}]}' >"$tmp/size"
placed p9 "--new-session cos-chief-leads"  # a tab holding another pane takes no lead
rm "$tmp/size"
chief_tab
touch "$tmp/no-reason"
printf 'Do p10.\n' >"$tmp/brief p10.md"
rm -f "$tmp/log"
err=$(REX_BLOCK= start p10 2>&1 >/dev/null) || fail "no parent: exited $?: $err"
rm "$tmp/no-reason"
[[ $err == "cos-start: this session has no Reason address: the lead's messages wait in the ledger inbox" ]] ||
  fail "no parent: stderr '$err'"
grep -qE -- "owner=claude-code:chief-conv parent=$" "$tmp/log" || fail "no parent: fields $(cat "$tmp/log")"
[[ $(tail -n 1 "$tmp/argv") == "rex-agents launch --new-session cos-chief-leads --name p10 "* ]] || fail "no parent: $(tail -n 1 "$tmp/argv")"
grep -qF 'is at the Reason address `none`' "$tmp/brief p10.terms.md" &&
  grep -qF 'Your parent is gone when its address is `none`' "$tmp/brief p10.terms.md" &&
  grep -qF 'ledger ask - "$LEDGER_AS: <the full message>" --to driver' "$tmp/brief p10.terms.md" ||
  fail "no parent: terms do not send to the inbox: $(head -c 600 "$tmp/brief p10.terms.md")"
long=$(printf 'l%.0s' {1..64})
[[ $(cd "$root/bin" && python3 -c 'import leadpane, sys; print(leadpane.leads_label("/x/" + sys.argv[1]))' "$long") =~ ^l{48}-[0-9a-f]{8}-leads$ ]] ||
  fail "a 64-character ledger name: no bounded leads label"
chief_tab

unset COS_LEAD_CONFIG
addendum="$tmp/addendum.md"
sed 's#CHIEF#me/cos-chief-home#g' "$root/agents/lead-codemode.md" >"$addendum"
codemode_heading=$(head -n 1 "$addendum")
# The Code Mode terms come last but for the repo's memory, which only a terms file holds ($2 names a brief).
ends_with_addendum() {
  local want=("$addendum")
  [[ -n ${2-} ]] || want+=("$tmp/memory.md")
  [[ $(grep -cxF -- "$codemode_heading" "$1") == 1 ]] && cmp -s <(tail -n "$(cat "${want[@]}" | grep -c '^')" "$1") <(cat "${want[@]}")
}
grep -qxF -- "$codemode_heading" "$tmp/brief a.terms.md" "$tmp/brief b.terms.md" && fail "default start appended the code-mode terms"
grep -q 'mode=' "$tmp/log" && fail "default start set a mode: $(cat "$tmp/log")"
grep -q CLAUDE_CODE_EXPERIMENTAL_CODE_MODE "$tmp/log" && fail "default start set Code Mode"
printf 'Try code mode.\n' >"$tmp/brief c.md"
rm -f "$tmp/log"
dry=$(start c --code-mode --dry-run) || fail "code mode dry run: exited $?"
[[ ! -e $tmp/log && ! -e $tmp/tasks/c ]] || fail "code mode dry run: changed state"
touch "$tmp/launch-down"
out=$(start c --code-mode 2>/dev/null) && fail "code mode launch down: exited 0"
[[ $out == "$dry" ]] || fail "code mode dry run printed
$dry
but the start ran
$out"
rm "$tmp/launch-down"
start c --code-mode >/dev/null || fail "code mode rerun: exited $?"
grep -qxF "ledger set c repo=$repo branch=feat-c worktree=$repo/.worktrees/feat-c account=default brief=$tmp/brief c.md done=PR green, 0 threads sha=$sha mode=codemode profile=lead harness=claude:opus:medium model=claude-opus-5-5 effort=medium owner=claude-code:chief-conv parent=me/cos-chief-home" "$tmp/log" ||
  fail "code mode: no mode field: $(cat "$tmp/log")"
[[ $(grep -cF -- "--append-system-prompt-file $tmp/brief c.terms.md --env COS_TERMS=$(digest "$tmp/brief c.terms.md") --env LEDGER_DIR=$LEDGER_DIR --env LEDGER_AS=c --env PATH=$root/shims:$PATH --env COS_ROLE=lead --env COS_PROFILE=lead --env CLAUDE_CODE_EXPERIMENTAL_CODE_MODE=1 --settings $psettings --disallowed-tools" "$tmp/log") == 2 ]] ||
  fail "code mode: launch $(cat "$tmp/log")"
ends_with_addendum "$tmp/brief c.terms.md" || fail "code mode: terms $(cat "$tmp/brief c.terms.md")"
[[ $(grep -c 'the Reason address `me/cos-chief-home`' "$tmp/brief c.terms.md") == 1 ]] || fail "code mode: lead terms not once"
cmp -s "$tmp/brief c.md" <(printf 'Try code mode.\n') || fail "code mode: brief $(cat "$tmp/brief c.md")"
# A rerun without --code-mode clears the mode an earlier, failed run recorded: cos terms --hook reads it.
printf 'Try code mode, then not.\n' >"$tmp/brief e.md"
touch "$tmp/launch-down"
start e --code-mode >/dev/null 2>&1 && fail "code mode then not: launch down exited 0"
rm "$tmp/launch-down" "$tmp/log"
start e >/dev/null || fail "code mode then not: rerun exited $?"
grep -q " parent=me/cos-chief-home mode=$" "$tmp/log" || fail "code mode then not: rerun kept the mode: $(cat "$tmp/log")"
ends_with_addendum "$tmp/brief e.terms.md" && fail "code mode then not: Code Mode terms kept"

grep -q 'requires=' "$tmp/log" && fail "a start with no --requires set requires: $(cat "$tmp/log")"
for bad in "a, b" A "" "a,,b"; do
  refuses "requires '$bad'" "cos-start: --requires takes skill names joined by commas, each [a-z0-9][a-z0-9:-]*, with no spaces: '$bad'" \
    s "${ok_args[@]}" --requires "$bad"
done
printf 'Run the skills.\n' >"$tmp/brief s.md"
rm -f "$tmp/log"
start s --requires no-comments,blast-radius >/dev/null || fail "requires: exited $?"
grep -qxF "ledger set s repo=$repo branch=feat-s worktree=$repo/.worktrees/feat-s account=default brief=$tmp/brief s.md done=PR green, 0 threads sha=$sha profile=lead harness=claude:opus:medium model=claude-opus-5-5 effort=medium requires=no-comments,blast-radius owner=claude-code:chief-conv parent=me/cos-chief-home" "$tmp/log" ||
  fail "requires: no requires field: $(cat "$tmp/log")"

grep -q 'check=' "$tmp/log" && fail "a start with no --check set check: $(cat "$tmp/log")"
for bad in "" "  " $'make lint\nmake test'; do
  refuses "--check '$bad'" "cos-start: --check takes the command CI runs on one line, such as 'make test': '$bad'" \
    k "${ok_args[@]}" --check "$bad"
done
printf 'Prove it locally.\n' >"$tmp/brief k.md"
rm -f "$tmp/log"
start k --check "make test" >/dev/null || fail "check: exited $?"
grep -qxF "ledger set k repo=$repo branch=feat-k worktree=$repo/.worktrees/feat-k account=default brief=$tmp/brief k.md done=PR green, 0 threads sha=$sha profile=lead harness=claude:opus:medium model=claude-opus-5-5 effort=medium check=make test owner=claude-code:chief-conv parent=me/cos-chief-home" "$tmp/log" ||
  fail "check: no check field: $(cat "$tmp/log")"

profile_heading='## Profile: lead'
needs_plugin="cos-start: profile lead needs the Claude Code plugin pstack@cursor-plugins: claude plugin install pstack@cursor-plugins"
printf 'Settle the design.\n' >"$tmp/brief p.md"
p_args=(p --repo "$repo" --branch feat-p --title "Lead p" --brief "$tmp/brief p.md" --done D)
refuses "unknown profile" "cos-start: no profile 'nope': cos profiles lists them" "${p_args[@]}" --profile nope
refuses "profile path" "cos-start: no profile '../lead': cos profiles lists them" "${p_args[@]}" --profile ../lead
COS_LEAD_CONFIG="$tmp/bare config" refuses "profile, no plugin in the lead's config" "$needs_plugin" "${p_args[@]}"
rm -rf "$memory"
rm -f "$tmp/log"
dry=$(start p --dry-run) || fail "profile dry run: exited $?"
[[ ! -e $tmp/log && ! -e $tmp/tasks/p && ! -e $memory ]] || fail "profile dry run: changed state"
touch "$tmp/launch-down"
out=$(start p 2>/dev/null) && fail "profile launch down: exited 0"
[[ $out == "$dry" ]] || fail "profile dry run printed
$dry
but the start ran
$out"
rm "$tmp/launch-down"
start p >/dev/null || fail "profile rerun: exited $?"
grep -qxF "ledger set p repo=$repo branch=feat-p worktree=$repo/.worktrees/feat-p account=default brief=$tmp/brief p.md done=PR green, 0 threads sha=$sha profile=lead harness=claude:opus:medium model=claude-opus-5-5 effort=medium owner=claude-code:chief-conv parent=me/cos-chief-home" "$tmp/log" ||
  fail "profile: no profile field: $(cat "$tmp/log")"
[[ $(grep -cxF -- "$profile_heading" "$tmp/brief p.terms.md") == 1 ]] || fail "profile: terms not once: $(cat "$tmp/brief p.terms.md")"
[[ $(grep -cxF -- '## Lead terms' "$tmp/brief p.terms.md") == 1 ]] || fail "profile: lead-only terms not once"
grep -qF -- 'Report to `me/cos-chief-home`' "$tmp/brief p.terms.md" || fail "profile: no chief in the lead-only terms"
[[ $(grep -c 'the Reason address `me/cos-chief-home`' "$tmp/brief p.terms.md") == 1 ]] || fail "profile: lead terms not once"
grep -qF -- "is \`$pstack/skills/poteto-mode/SKILL.md\`" "$tmp/brief p.terms.md" || fail "profile: no plugin path: $(cat "$tmp/brief p.terms.md")"
[[ $(grep -cxF -- "$skill_line" "$tmp/brief p.terms.md") == 1 && $(grep -cxF -- "$adapter_line" "$tmp/brief p.terms.md") == 1 ]] ||
  fail "profile: inlined files not once: $(cat "$tmp/brief p.terms.md")"
[[ $(grep -nxF -- "$skill_line" "$tmp/brief p.terms.md" | cut -d: -f1) -lt $(grep -nxF -- "$adapter_line" "$tmp/brief p.terms.md" | cut -d: -f1) ]] ||
  fail "profile: inlined files out of order"
grep -q -e PLUGIN -e CHIEF -e '^use_when:' "$tmp/brief p.terms.md" && fail "profile: a placeholder or the frontmatter is in the terms"
cmp -s "$tmp/brief p.md" <(printf 'Settle the design.\n') || fail "profile: brief $(cat "$tmp/brief p.md")"
[[ ! -e $memory && ! -e $HOME/.local/state/cos/memory ]] || fail "profile: a start made a memory folder"
[[ $(grep -cF -- "--env PATH=$root/shims:$PATH --env COS_ROLE=lead --env COS_PROFILE=lead --settings $psettings --disallowed-tools" "$tmp/log") == 2 ]] ||
  fail "profile: launch without the lead's settings: $(cat "$tmp/log")"
touch "$tmp/no-settings"
printf 'Old rex, profile.\n' >"$tmp/brief q.md"
rm -f "$tmp/log"
err=$(start q 2>&1 >/dev/null) || fail "profile, no --settings: exited $?"
[[ $err == "cos-start: rex-agents launch lacks --settings: the lead keeps its own skills and plugins, not profile lead's
cos-start: rex-agents launch lacks --settings: the lead runs without cos's merge guard and writes its own memory" ]] ||
  fail "profile, no --settings: stderr $err"
grep -q -- '--settings' "$tmp/log" && fail "profile, no --settings: passed it: $(cat "$tmp/log")"
rm "$tmp/no-settings"

# A user profile names its harness, skills and plugins; --harness overrides the harness for one launch.
mkdir -p "$HOME/.config/cos/profiles/trial" "$HOME/.claude/skills/craft" "$HOME/.claude/skills/other" "$HOME/.claude/skills/agent-browser"
touch "$HOME/.claude/skills/craft/SKILL.md" "$HOME/.claude/skills/other/SKILL.md" "$HOME/.claude/skills/agent-browser/SKILL.md"
printf -- '---\ndescription: Trial.\nharness: claude:sonnet:high\nskills: craft\nplugins:\nmemory: ./memory\n---\n## Profile: trial\n' \
  >"$HOME/.config/cos/profiles/trial/PROFILE.md"
printf 'Try it.\n' >"$tmp/brief t.md"
t_args=(t --repo "$repo" --branch feat-t --title "Lead t" --brief "$tmp/brief t.md" --done D)
refuses "bad harness" "cos-start: unknown harness 'gpt'. Use one of: claude, codex" "${t_args[@]}" --profile trial --harness gpt:x --why trial
refuses "harness, no model" "cos-start: invalid harness spec 'claude': expected harness:model[:effort]" "${t_args[@]}" --harness claude --why trial
refuses "harness, no why" 'cos-start: --harness needs --why "<reason>": the pick and its reason go on the task' "${t_args[@]}" --harness claude:sonnet
for bad in "" "  " $'one\ntwo'; do
  refuses "--why '$bad'" "cos-start: --why takes the reason for the pick on one line: '$bad'" "${t_args[@]}" --harness claude:sonnet --why "$bad"
done
rm -f "$tmp/log"
start t --profile trial >/dev/null || fail "user profile: exited $?"
grep -qF -- "--model claude-sonnet-5-5 --effort high --permission-mode bypassPermissions" "$tmp/log" ||
  fail "user profile: not its harness: $(cat "$tmp/log")"
# Its memory key is ignored: a lead writes no memory of its own.
grep -qF -- "--settings $(guarded '{"skillOverrides":{"other":"off"},"enabledPlugins":{"pstack@cursor-plugins":false}}') --disallowed-tools" "$tmp/log" ||
  fail "user profile: settings $(cat "$tmp/log")"
[[ ! -e $HOME/.config/cos/profiles/trial/memory ]] || fail "user profile: made its memory folder"
grep -qF -- "profile=trial harness=claude:sonnet:high model=claude-sonnet-5-5 effort=high owner=" "$tmp/log" ||
  fail "user profile: no harness, model or effort field: $(cat "$tmp/log")"
# A skill only the launch worktree holds is turned off too, not just those in --repo's checkout.
git -C "$repo" worktree add -q -b feat-w "$repo/.worktrees/feat-w"
mkdir -p "$repo/.worktrees/feat-w/.claude/skills/wtonly"
touch "$repo/.worktrees/feat-w/.claude/skills/wtonly/SKILL.md"
printf 'Worktree skill.\n' >"$tmp/brief w.md"
rm -f "$tmp/log"
start w --profile trial >/dev/null ||
  fail "worktree skill: exited $?"
grep -qF -- "--settings {\"skillOverrides\":{\"other\":\"off\",\"wtonly\":\"off\"}," "$tmp/log" ||
  fail "worktree skill: not turned off: $(cat "$tmp/log")"
printf 'Try fable.\n' >"$tmp/brief u.md"
over="cos-start: claude-fable-5-2 at effort max is over the limits in $HOME/.config/cos/limits.json: claude-fable-*:high; only the human allows more, for one task: ledger ask <task> \"limit_override=claude-fable-*:max claude-fable-5-2 at max: <why>\" --to human"
refuses "harness over the limits" "$over" u --repo "$repo" --branch feat-u --title "Lead u" --brief "$tmp/brief u.md" --done D \
  --profile trial --harness claude:fable:max --why "a hard design"
[[ ! -e $tmp/tasks/u ]] && ! git -C "$repo" rev-parse -q --verify feat-u >/dev/null || fail "harness over the limits: changed state"
rm -f "$tmp/log"
start u --profile trial --harness claude:fable:high --why "a hard design" >/dev/null || fail "harness override: exited $?"
grep -qF -- "--model claude-fable-5-2 --effort high --permission-mode" "$tmp/log" || fail "harness override: $(cat "$tmp/log")"
grep -qF -- "profile=trial harness=claude:fable:high model=claude-fable-5-2 effort=high why=a hard design owner=" "$tmp/log" ||
  fail "harness override: field $(cat "$tmp/log")"
# Only a human's approval of an ask to the human naming the override and its effort allows it, for that task.
printf 'Try fable at xhigh.\n' >"$tmp/brief fx.md"
jq -n '{id: "fx", state: "todo", fields: {limit_override: "claude-fable-*:xhigh"}, history: [{kind: "ask", seq: 5, at: "T",
  to: "human", text: "limit_override=claude-fable-*:xhigh claude-fable-5-2 at xhigh: the design is subtle"}]}' >"$tmp/tasks/fx.json"
refuses "an override no human approved" \
  "cos-start: claude-fable-5-2 at effort xhigh is over the limits in $HOME/.config/cos/limits.json: claude-fable-*:high; only the human allows more, for one task: ledger ask fx \"limit_override=claude-fable-*:xhigh claude-fable-5-2 at xhigh: <why>\" --to human" \
  fx --repo "$repo" --branch feat-fx --title "Lead fx" --brief "$tmp/brief fx.md" --done D --harness claude:fable:xhigh --why "subtle design"
jq '.history += [{kind: "decision", seq: 6, at: "T", by: "human", verdict: "approve", n: 5}]' "$tmp/tasks/fx.json" >"$tmp/fx.new" &&
  mv "$tmp/fx.new" "$tmp/tasks/fx.json"
rm -f "$tmp/log"
start fx --harness claude:fable:xhigh --why "subtle design" >/dev/null || fail "an approved override: exited $?"
grep -qF -- "--model claude-fable-5-2 --effort xhigh --permission-mode" "$tmp/log" || fail "an approved override: $(cat "$tmp/log")"
printf 'Try codex.\n' >"$tmp/brief v.md"
mkdir -p "$HOME/.config/cos/profiles/bare"
printf -- '---\ndescription: Bare.\n---\n## Profile: bare\n' >"$HOME/.config/cos/profiles/bare/PROFILE.md"
rm -f "$tmp/log"
start v --profile bare --harness codex:gpt-6.1-sol --why "a codex trial" >/dev/null || fail "codex harness: exited $?"
grep -qF -- "--model gpt-6.1-sol --effort medium --task-file $tmp/brief v.md --append" "$tmp/log" || fail "codex harness: $(cat "$tmp/log")"
grep -q -e --permission-mode -e --disallowed-tools -e --settings -e COS_TERMS "$tmp/log" && fail "codex harness: a Claude flag: $(cat "$tmp/log")"
# Codex's own memories, shared by every Codex session of the user, are not written by a lead.
grep -qF -- " --config memories.generate_memories=false" "$tmp/log" || fail "codex harness: writes Codex's memories: $(cat "$tmp/log")"
grep -qF -- "sha=$sha profile=bare harness=codex:gpt-6.1-sol:medium model=gpt-6.1-sol effort=medium why=a codex trial owner=" "$tmp/log" ||
  fail "codex harness: field $(cat "$tmp/log")"
cmp -s "$tmp/brief v.terms.md" <(cat "$root/agents/harness/codex.md"; echo; sed 's#CHIEF#me/cos-chief-home#g' "$root/agents/lead.md"; echo '## Profile: bare'; memory_terms) ||
  fail "codex harness: terms not the Codex preface, lead.md and the profile's: $(head -c 300 "$tmp/brief v.terms.md")"
# A Codex lead gets cos's hook on each event it reads through rex-agents launch --config, and no lead without it.
# Codex runs a hook with zsh -c, which reads ~/.zshenv first: the hook names the lead's PATH, so a startup file (here
# bash's BASH_ENV) that puts another cos first does not pick it.
hooks=$(python3 - "$tmp/launch.jsonl" <<'PY'
import json, re, sys
argv = json.loads(open(sys.argv[1]).readlines()[-1])
pairs = [argv[i + 1] for i, a in enumerate(argv[:-1]) if a in ("--config", "--env")]
hooks = {k[len("hooks."):]: json.loads(re.fullmatch(r'\[\{matcher="\*",hooks=\[\{type="command",command=("(?:[^"\\]|\\.)*"),'
                                                     r'timeout=10\}\]\}\]', v).group(1))
         for k, v in (p.split("=", 1) for p in pairs) if k.startswith("hooks.")}
print(json.dumps({"hooks": hooks, "path": next(p[len("PATH="):] for p in pairs if p.startswith("PATH="))}))
PY
)
[[ $(jq -c '.hooks | keys' <<<"$hooks") == '["PostToolUse","PreToolUse","SessionEnd","SessionStart","Stop"]' ]] &&
  [[ $(jq -r '[.hooks[]] | unique | length' <<<"$hooks") == 1 ]] || fail "codex hooks: $hooks"
cmd=$(jq -r .hooks.Stop <<<"$hooks")
[[ $cmd == "PATH="*" cos claim-hook --harness codex || true" ]] || fail "codex hook: $cmd"
echo "export PATH=$tmp/decoy:\$PATH" >"$tmp/startup"
got=$(BASH_ENV=$tmp/startup PATH=/usr/bin:/bin bash -c "${cmd%% cos claim-hook*}; printf %s \"\$PATH\"")
[[ $got == "$(jq -r .path <<<"$hooks")" ]] || fail "codex hook: PATH '$got', want the lead's: $hooks"
touch "$tmp/no-config"
printf 'Try codex hooks.\n' >"$tmp/brief vh.md"
refuses "codex lead, no --config" "cos-start: a Codex lead needs rex-agents launch --config for cos's hooks: update rex-agents" \
  vh --repo "$repo" --branch feat-vh --title "Lead vh" --brief "$tmp/brief vh.md" --done "PR green" --profile bare --harness codex:gpt-6.1-sol --why trial
rm "$tmp/no-config"
# An overlay may hold keys and no terms: the lead's terms end with PROFILE.md's.
mkdir -p "$HOME/.config/cos/profiles/keysonly"
printf -- '---\ndescription: Keys.\n---\n## Profile: keysonly\n' >"$HOME/.config/cos/profiles/keysonly/PROFILE.md"
printf -- '---\npermission_mode: auto\n---\n' >"$HOME/.config/cos/profiles/keysonly/on-claude.md"
printf 'Keys only.\n' >"$tmp/brief ko.md"
rm -f "$tmp/log"
start ko --profile keysonly >/dev/null || fail "keys-only overlay: exited $?"
grep -qF -- "--permission-mode auto --task-file $tmp/brief ko.md" "$tmp/log" || fail "keys-only overlay: launch $(cat "$tmp/log")"
cmp -s "$tmp/brief ko.terms.md" <(cat "$root/agents/harness/claude-code.md"; echo; sed 's#CHIEF#me/cos-chief-home#g' "$root/agents/lead.md"; echo '## Profile: keysonly'; memory_terms) ||
  fail "keys-only overlay: terms $(cat "$tmp/brief ko.terms.md")"
# Terms at the end of a brief (an old rex-agents): a sed that fails on any of the profile's files fails the terms step,
# not only one on its last file.
mkdir -p "$tmp/badsed"
cat >"$tmp/badsed/sed" <<SH
#!/bin/sh
for a; do last=\$a; done
case "\$*:\$last" in *"s#PLUGIN#"*:*/PROFILE.md) echo "sed: PROFILE.md: unreadable" >&2; exit 1 ;; esac
exec $(command -v sed) "\$@"
SH
chmod +x "$tmp/badsed/sed"
printf 'Bad sed.\n' >"$tmp/brief bs.md"
touch "$tmp/old-rex"
err=$(PATH="$tmp/badsed:$PATH" start bs 2>&1 >/dev/null) && fail "profile terms, a failed sed: exited 0"
rm "$tmp/old-rex"
grep -qxF "cos-start: profile-terms failed: sed: PROFILE.md: unreadable" <<<"$err" || fail "profile terms, a failed sed: stderr $err"
# A profile's permission_mode sets the lead's (identities.py records it on the task from the worker's record,
# covered in tests/test_directory.py).
mkdir -p "$HOME/.config/cos/profiles/autolead" "$HOME/.config/cos/profiles/badmode"
printf -- '---\ndescription: Auto.\npermission_mode: auto\n---\n## Profile: autolead\n' >"$HOME/.config/cos/profiles/autolead/PROFILE.md"
printf -- '---\ndescription: Bad.\npermission_mode: yolo\n---\n## Profile: badmode\n' >"$HOME/.config/cos/profiles/badmode/PROFILE.md"
printf 'Try auto.\n' >"$tmp/brief am.md"
grep -qF -- "--effort medium --permission-mode auto --task-file" <<<"$(start am --profile autolead --dry-run)" ||
  fail "auto profile: dry run $(start am --profile autolead --dry-run)"
rm -f "$tmp/log"
start am --profile autolead >/dev/null || fail "auto profile: exited $?"
grep -qF -- "--effort medium --permission-mode auto --task-file" "$tmp/log" || fail "auto profile: launch $(cat "$tmp/log")"
printf 'Try yolo.\n' >"$tmp/brief bm.md"
refuses "unknown permission mode" "cos-start: profile badmode: unknown permission_mode 'yolo': use one of acceptEdits, auto, bypassPermissions, dontAsk, manual, plan" \
  bm --repo "$repo" --branch feat-bm --title "Lead bm" --brief "$tmp/brief bm.md" --done D --profile badmode
[[ ! -e $tmp/tasks/bm.json ]] && ! git -C "$repo" rev-parse -q --verify feat-bm >/dev/null || fail "unknown permission mode: changed state"

# Every start with no --profile runs the lead: --profile default refuses, and COS_DEFAULT_PROFILE changes nothing.
printf 'Default profile.\n' >"$tmp/brief dp.md"
dp_args=(dp --repo "$repo" --branch feat-dp --title "Lead dp" --brief "$tmp/brief dp.md" --done D)
refuses "--profile default" "cos-start: --profile default is gone: every lead runs the lead profile, so omit --profile; for small work pass a lower effort with --harness" \
  "${dp_args[@]}" --profile default
# A new task's --profile poteto-sol refuses too: it would launch Codex with no --why. --recover keeps it (below).
refuses "--profile poteto-sol" "cos-start: profile poteto-sol is gone: pass --harness codex:gpt-6.2-sol:high --why <reason>" \
  "${dp_args[@]}" --profile poteto-sol
[[ ! -e $tmp/tasks/dp ]] || fail "--profile default: made the task"
lead_dry=$(start dp --dry-run) || fail "lead dry run: exited $?"
[[ $(COS_DEFAULT_PROFILE=tester start dp --dry-run) == "$lead_dry" ]] || fail "COS_DEFAULT_PROFILE: not ignored"
[[ $(start dp --profile lead --dry-run) == "$lead_dry" ]] || fail "--profile lead: not a start with no --profile"
# An old name of the lead starts the lead and records its name.
[[ $(start dp --profile poteto --dry-run) == "$lead_dry" ]] || fail "--profile poteto: not the lead"
grep -qF -- "profile=lead harness=claude:fable:high model=claude-fable-5-2 effort=high why=trial owner=" <<<"$(start dp --harness claude:fable:high --why trial --dry-run)" ||
  fail "lead: --harness did not override its harness"

# The lead on a Codex harness takes its Codex overlay; a Codex profile with inline files requires the
# developer-instruction channel, even with a legacy brief.
export CODEX_HOME="$tmp/codex settings"
sol_skill="$CODEX_HOME/plugins/cache/pstack-claude/pstack/0.9/skills/poteto-mode"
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
printf '%s\n' "$repo" >"$tmp/plugin-cwd"
printf 'Try Sol.\n' >"$tmp/brief sol.md"
sed 's/CHIEF/old\/chief/g' "$root/agents/lead.md" >>"$tmp/brief sol.md"
cp "$tmp/brief sol.md" "$tmp/legacy-sol.md"
sol=(--harness codex:gpt-6.2-sol:high --why sol)
sol_args=(sol --repo "$repo" --branch feat-sol --title "Lead sol" --brief "$tmp/brief sol.md" --done D "${sol[@]}")
printf '{"installed":[]}\n' >"$tmp/codex-plugins.json"
refuses "Sol, no plugin" "cos-start: profile lead needs the installed and enabled Codex plugin pstack@pstack-claude" "${sol_args[@]}"
printf '{"installed":[{"pluginId":"pstack@pstack-claude","version":"0.9","enabled":true}]}\n' >"$tmp/codex-plugins.json"
refuses "Sol, --account" "cos-start: --account picks a Claude Code account: a codex lead takes none" "${sol_args[@]}" --account work
touch "$tmp/old-rex"
refuses "Sol, old rex" "cos-start: profile lead needs rex-agents launch --append-system-prompt-file: update rex-agents" "${sol_args[@]}"
[[ ! -e $tmp/tasks/sol && ! -e $repo/.worktrees/feat-sol ]] || fail "Sol refusals changed state"
rm "$tmp/old-rex"
sol_worktree="$repo/.worktrees/feat-sol"
git -C "$repo" worktree add -q -b feat-sol "$sol_worktree"
printf '%s\n' "$sol_worktree" >"$tmp/plugin-cwd"
start sol "${sol[@]}" --dry-run >/dev/null || fail "Sol profile: dry run exited $?"
[[ ! -e $tmp/log && ! -e $tmp/tasks/sol ]] || fail "Sol dry run changed state"
start sol "${sol[@]}" >/dev/null || fail "Sol profile: exited $?"
grep -qF -- "--model gpt-6.2-sol --effort high --task-file $tmp/brief sol.md --append-system-prompt-file $tmp/brief sol.terms.md" "$tmp/log" ||
  fail "Sol: missing developer instructions: $(cat "$tmp/log")"
grep -q -e --permission-mode -e --disallowed-tools -e --settings -e COS_TERMS "$tmp/log" && fail "Sol: got a Claude flag"
grep -qF -- "--env CODEX_HOME=$CODEX_HOME" "$tmp/log" || fail "Sol: lost the caller's Codex configuration"
grep -qF -- "profile=lead harness=codex:gpt-6.2-sol:high model=gpt-6.2-sol effort=high why=sol owner=" "$tmp/log" ||
  fail "Sol: missing ledger fields: $(cat "$tmp/log")"
grep -qxF -- '## Lead terms' "$tmp/brief sol.terms.md" || fail "Sol: missing shared lead terms"
[[ $(grep -cxF -- "$profile_heading" "$tmp/brief sol.terms.md") == 1 ]] || fail "Sol: profile heading not once"
grep -q '^Work in poteto-mode' "$tmp/brief sol.terms.md" || fail "Sol: missing the Codex overlay's terms"
grep -q -e '^You work in poteto-mode' -e '^codex_plugin:' -e '^inline:' -e PLUGIN "$tmp/brief sol.terms.md" &&
  fail "Sol: the Claude terms, a frontmatter line or a placeholder in the terms"
grep -qF -- "$sol_skill" "$tmp/brief sol.terms.md" || fail "Sol: missing Codex plugin path"
cmp -s <(tail -n "$((3 + $(grep -c '^' "$tmp/memory.md")))" "$tmp/brief sol.terms.md") <(printf "Pstack skill.\n\nCodex adapter.\n"; memory_terms) ||
  fail "Sol: inlined files out of order"
cmp -s "$tmp/brief sol.md" "$tmp/legacy-sol.md" || fail "Sol: changed the legacy brief"
# cos terms renders, from the fields cos start records, the terms cos start wrote: the lead on Codex, then on Claude
# Code. The stub ledger keeps a task's fields once its tasks/<task>.json exists.
git -C "$repo" worktree add -q -b feat-tx "$repo/.worktrees/feat-tx"
printf '%s\n' "$repo/.worktrees/feat-tx" >"$tmp/plugin-cwd"
for t in tx tc; do
  printf 'Check the terms.\n' >"$tmp/brief $t.md"
  jq -n --arg t "$t" '{id: $t, state: "todo", fields: {}, history: []}' >"$tmp/tasks/$t.json"
done
start tx "${sol[@]}" >/dev/null || fail "terms on Codex: exited $?"
[[ $(jq -r '"\(.fields.profile) \(.fields.harness)"' "$tmp/tasks/tx.json") == "lead codex:gpt-6.2-sol:high" ]] ||
  fail "terms on Codex: fields $(jq -c .fields "$tmp/tasks/tx.json")"
same_terms tx "$tmp/brief tx.terms.md" || fail "terms on Codex: cos terms renders other terms: $(hook tx 0123456789abcdef)"
unset CODEX_HOME
start tc >/dev/null || fail "terms on Claude Code: exited $?"
[[ $(jq -r '"\(.fields.profile) \(.fields.harness)"' "$tmp/tasks/tc.json") == "lead claude:opus:medium" ]] ||
  fail "terms on Claude Code: fields $(jq -c .fields "$tmp/tasks/tc.json")"
grep -qF -- "--env COS_TERMS=$(digest "$tmp/brief tc.terms.md") " "$tmp/log" || fail "terms on Claude Code: launched without its digest"
same_terms tc "$tmp/brief tc.terms.md" || fail "terms on Claude Code: cos terms renders other terms: $(hook tc 0123456789abcdef)"
printf 'State root.\n' >"$tmp/brief ts.md"
COS_STATE="$tmp/state root" start ts >/dev/null || fail "state root: exited $?"
grep -qF -- "--env COS_STATE=$tmp/state root " "$tmp/log" || fail "state root: the lead lost the caller's COS_STATE: $(cat "$tmp/log")"
grep -qF -- "Edit(/$tmp/state root/memory/**)" "$tmp/log" ||
  fail "state root: deny rule not under it: $(cat "$tmp/log")"

touch "$tmp/old-rex" "$tmp/launch-down"
printf 'Old rex.\n' >"$tmp/brief d.md"
rm -f "$tmp/log"
err=$(start d --code-mode 2>&1 >/dev/null) && fail "old rex launch down: exited 0"
grep -qxF "cos-start: rex-agents launch lacks --append-system-prompt-file: the terms go at the end of the brief" <<<"$err" ||
  fail "old rex: stderr $err"
rm "$tmp/launch-down"
start d --code-mode >/dev/null 2>&1 || fail "old rex rerun: exited $?"
grep -q -- --append-system-prompt-file "$tmp/log" && fail "old rex: passed the flag: $(cat "$tmp/log")"
[[ ! -e "$tmp/brief d.terms.md" ]] || fail "old rex: wrote a terms file"
head -1 "$tmp/brief d.md" | grep -qxF 'Old rex.' || fail "old rex: brief lost its text"
[[ $(grep -c 'the Reason address `me/cos-chief-home`' "$tmp/brief d.md") == 1 ]] || fail "old rex: lead terms not once"
ends_with_addendum "$tmp/brief d.md" brief || fail "old rex: brief $(cat "$tmp/brief d.md")"
rm "$tmp/old-rex"
: >"$tmp/workers"
echo todo >"$tmp/tasks/d"
rm -f "$tmp/log"
start d --code-mode >/dev/null || fail "old brief rerun: exited $?"
grep -q -- --append-system-prompt-file "$tmp/log" && fail "old brief rerun: passed the flag: $(cat "$tmp/log")"
[[ ! -e "$tmp/brief d.terms.md" && $(grep -c '^## Terms' "$tmp/brief d.md") == 1 ]] ||
  fail "old brief rerun: terms moved or doubled"
grep -q -e COS_TERMS -e 'cos terms' "$tmp/log" && fail "old brief rerun: a terms reload with no terms file: $(cat "$tmp/log")"

unset COS_LEAD_CONFIG
gitc() { git -C "$rwt" -c user.name=t -c user.email=t@t "$@"; }
rwt="$repo/.worktrees/feat-r"
git init -q --bare "$tmp/origin.git"
git -C "$repo" worktree add -q -b feat-r "$rwt"
gitc commit -q --allow-empty -m pushed
gitc remote add origin "$tmp/origin.git"
# The repo's memory folder is now its origin's <owner>-<repo>: the origin path's last two parts.
mem_key="${tmp##*/}-origin"
memory_terms >"$tmp/memory.md"
gitc push -q -u origin feat-r 2>/dev/null
gitc commit -q --allow-empty -m 'unpushed work'
echo wip >"$rwt/wip.txt"
rbrief="$tmp/brief r.md"
{ printf 'Ship r.\n\n'; sed 's#CHIEF#me/old-chief#g' "$root/agents/lead.md"; } >"$rbrief"
jq -n --arg b "$rbrief" --arg w "$rwt" --arg r "$repo" '{id: "r", state: "review", fields: {repo: $r, brief: $b, worktree: $w,
  branch: "feat-r", pr: "https://github.com/o/r/pull/7", done: "PR green, 0 threads"}, history: [
  {kind: "say", seq: 3, at: "T1", actor: "r", text: "lesson: x was wrong -> y; f.py:3"},
  {kind: "set", seq: 4, at: "T2", actor: "r", fields: {state: "review"}},
  {kind: "say", seq: 5, at: "T3", actor: "driver", text: "decision: keep z\nnot w"},
  {kind: "say", seq: 6, at: "T4", actor: "r", text: "quoting: You own this work until its PR merges. Your parent, the session that launched you with `cos start`, is at the Reason address `x`"}]}' >"$tmp/tasks/r.json"
cp "$tmp/tasks/r.json" "$tmp/r.before"
recover() { "$root/bin/cos-start" --recover r "$@"; }
new1="$rbrief.recover-1.md"

jq '.state = "dropped"' "$tmp/r.before" >"$tmp/tasks/r.json"
refuses "recover dropped" "cos-start: task r is dropped: nothing to recover" --recover r
cp "$tmp/r.before" "$tmp/tasks/r.json"
echo r >"$tmp/workers"
refuses "recover live" "cos-start: r has a live worker: recovery is for a lost conversation" --recover r
: >"$tmp/workers"
touch "$tmp/pr-merged"
refuses "recover merged" "cos-start: r's PR https://github.com/o/r/pull/7 is merged: cos close r, never resume it" --recover r
refuses "recover merged, dry run" "cos-start: r's PR https://github.com/o/r/pull/7 is merged: cos close r, never resume it" --recover r --dry-run
rm "$tmp/pr-merged"
touch "$tmp/pr-flip"
rm -f "$tmp/log"; status=0
err=$(recover 2>&1 >/dev/null) || status=$?
[[ $status -eq 1 && $err == "cos-start: r's PR https://github.com/o/r/pull/7 is merged: cos close r, never resume it" ]] ||
  fail "recover, PR merged after the first read: exited $status with '$err'"
! grep -q 'launch' "$tmp/log" && cmp -s "$tmp/r.before" "$tmp/tasks/r.json" ||
  fail "recover, PR merged after the first read: launched or changed the task: $(cat "$tmp/log")"
rm "$tmp/pr-flip" "$tmp/pr-flipped"
# A lead with a rex-agents record: one that exited cleanly or runs elsewhere is never reopened, checked after the refresh.
owner=claude-code:own-r; oh=$(printf %s "$owner" | shasum -a 256 | cut -c 1-16)
recs=$tmp/home/.local/state/rex-agents
mkdir -p "$recs/workers/$oh" "$tmp/state/.sessions/ended"
echo '{"kind": "claude", "id": "conv-r"}' >"$recs/workers/$oh/r.json"
jq --arg o "$owner" '.fields.owner = $o' "$tmp/r.before" >"$tmp/tasks/r.json"
echo logout >"$tmp/state/.sessions/ended/claude-code:conv-r"
for case in clean far; do
  [[ $case == far ]] && { rm "$tmp/state/.sessions/ended/claude-code:conv-r"; touch "$tmp/elsewhere"; }
  want=$([[ $case == clean ]] && echo "cos-start: r's lead exited cleanly, so cos never resumes it" || echo "cos-start: r's lead runs elsewhere (me/far)")
  rm -f "$tmp/log"; status=0
  err=$(recover 2>&1 >/dev/null) || status=$?
  [[ $status -eq 1 && $err == "$want" ]] || fail "recover, $case: exited $status with '$err'"
  ! grep -qE '^rex-agents|launch' "$tmp/log" || fail "recover, $case: resumed or launched: $(cat "$tmp/log")"
done
rm -rf "$recs" "$tmp/state/.sessions" "$tmp/elsewhere"
cp "$tmp/r.before" "$tmp/tasks/r.json"

touch "$tmp/resumable"
# The resume is placed by the same rule as a launch: a new tab of the playground (none yet), else --with a lead in a
# tab with room; cos writes no rex-agents record.
rm -f "$tmp/log"
out=$(recover) || fail "recover resumable: exited $?"
[[ $(tail -n 1 <<<"$out") == "cos-start: rex-agents resume reopened r: nothing to recover" ]] ||
  fail "recover resumable: got '$out'"
[[ $(head -1 "$tmp/log") == "wt-impl feat-r in $repo" && $(sed 1d "$tmp/log" | cut -d ' ' -f 1-6) == "rex-agents resume --new-session cos-chief-leads --name r" && ! -e $new1 ]] ||
  fail "recover resumable: ran $(cat "$tmp/log")"
[[ $(tail -n 1 "$tmp/argv") == "rex-agents resume --new-session cos-chief-leads --name r --task "* ]] ||
  fail "recover resumable: not a new playground tab: $(tail -n 1 "$tmp/argv")"
[[ ! -e $tmp/home/.local/state/rex-agents ]] || fail "recover resumable: cos wrote rex-agents state"
playground 1
echo '{"columns": 281, "rows": 71, "desired": [{"columns": 281, "rows": 71}]}' >"$tmp/size"
: >"$tmp/workers"
recover >/dev/null || fail "recover, a playground tab with room: exited $?"
[[ $(tail -n 1 "$tmp/argv") == "rex-agents resume --with l0 --name r --task "* ]] ||
  fail "recover, a playground tab with room: $(tail -n 1 "$tmp/argv")"
rm "$tmp/size"
chief_tab
cp "$tmp/r.before" "$tmp/tasks/r.json"
rm "$tmp/resumable"
: >"$tmp/workers"
jq '.fields.owner = "claude-code:old-chief"' "$tmp/r.before" >"$tmp/tasks/r.json"
touch "$tmp/resumable"
rm -f "$tmp/resumed-as"
recover >/dev/null || fail "recover as owner: exited $?"
[[ $(cat "$tmp/resumed-as") == "resume as old-chief" ]] || fail "recover as owner: '$(cat "$tmp/resumed-as")'"
rm "$tmp/resumable"
: >"$tmp/workers"
cp "$tmp/r.before" "$tmp/tasks/r.json"

rm -f "$tmp/log"
dry=$(recover --dry-run) || fail "recover dry run: exited $?"
[[ ! -e $tmp/log && ! -e $new1 ]] || fail "recover dry run: changed state"
cmp -s "$tmp/r.before" "$tmp/tasks/r.json" || fail "recover dry run: changed the task"
touch "$tmp/owner-only"
grep -qF 'pull/7 (state unknown: GraphQL: Could not resolve to a Repository)' <<<"$(recover --dry-run)" ||
  fail "recover, owner not logged in: no unknown state"
refuses "recover unread PR" "cos-start: r's PR state cannot be read, so it is not resumed" --recover r
touch "$tmp/owner-login"
grep -qF 'pull/7 (OPEN)' <<<"$(recover --dry-run)" || fail "recover: PR not read with the owner's token"
rm "$tmp/owner-only" "$tmp/owner-login"

printf 'my notes\n' >"$rbrief.recover-1.terms.md"
rm -f "$tmp/log"
status=0
err=$(recover 2>&1 >/dev/null) || status=$?
[[ $status -eq 1 && $err == "cos-start: $rbrief.recover-1.terms.md exists without the lead terms: move it" ]] ||
  fail "recover foreign terms file: exited $status with '$err'"
[[ $(grep -cv -e '^rex-agents resume ' -e '^wt-impl ' "$tmp/log") == 0 ]] || fail "recover foreign terms file: ran $(cat "$tmp/log")"
[[ $(cat "$rbrief.recover-1.terms.md") == 'my notes' && ! -e $new1 ]] || fail "recover foreign terms file: changed files"
cmp -s "$tmp/r.before" "$tmp/tasks/r.json" || fail "recover foreign terms file: changed the task"
rm "$rbrief.recover-1.terms.md"

touch "$tmp/launch-down"
status=0
out=$(recover 2>"$tmp/err") || status=$?
[[ $status -eq 1 && $(head -1 "$tmp/err") == "cos-start: launch failed: rex-agents: error: Rex is down" ]] ||
  fail "recover launch down: exited $status, stderr $(cat "$tmp/err")"
[[ $out == "$(head -n "$(grep -c '^' <<<"$out")" <<<"$dry")" ]] || fail "recover dry run printed
$dry
but the recovery ran
$out"
grep -qxF "ledger say r recover failed: launch: rex-agents: error: Rex is down" "$tmp/log" ||
  fail "recover launch down: not on the task: $(cat "$tmp/log")"
[[ -f $new1 ]] || fail "recover: no brief $new1"
for want in 'Ship r.' 'PR green, 0 threads' "$(git -C "$rwt" rev-parse HEAD)" \
  'https://github.com/o/r/pull/7 (OPEN)' 'unpushed work' '?? wip.txt' \
  '- #3 T1 r: lesson: x was wrong -> y; f.py:3' '- #5 T3 driver: decision: keep z' '  not w'; do
  grep -qF -- "$want" "$new1" || fail "recover brief lacks '$want':
$(cat "$new1")"
done
grep -q 'me/old-chief' "$new1" && fail "recover brief kept the old terms"
terms1="$rbrief.recover-1.terms.md"
no_sentinel "lessons: another task's lesson in a recover brief or its terms" "$new1" "$terms1"
grep -q '^## Terms' "$new1" && fail "recover brief holds the terms"
cmp -s "$terms1" <(lead_terms me/cos-chief-home) || fail "recover terms file: $(cat "$terms1")"
[[ $(sed -n '/^- Unpushed/,/^- Uncommitted/p' "$new1" | grep -c '^[0-9a-f]\{7,\} ') == 1 ]] ||
  fail "recover brief: want one unpushed commit in $(cat "$new1")"

rm "$tmp/launch-down" "$tmp/log"
# A task with no profile field (a plain lead's, before the lead profile) recovers as the lead and records it.
[[ $(jq -r '.fields.profile // ""' "$tmp/r.before") == "" ]] || fail "recover rerun: task r has a profile"
out=$(recover) || fail "recover rerun: exited $?"
[[ $(tail -n 1 <<<"$out") == "cos-start: recovered r in $rwt from $new1" ]] || fail "recover rerun: got '$out'"
[[ ! -e $rbrief.recover-2.md ]] || fail "recover rerun: wrote a second brief"
[[ $(grep -c '^## Terms' "$terms1") == 1 ]] || fail "recover rerun: terms added $(grep -c '^## Terms' "$terms1") times"
grep -q '^## Terms' "$new1" && fail "recover rerun: brief holds the terms"
[[ $(grep -c '^rex-agents launch ' "$tmp/log") == 1 ]] || fail "recover rerun: launches $(cat "$tmp/log")"
grep -qF -- "--name r --cwd $rwt --model claude-opus-5-5 --effort medium --permission-mode bypassPermissions --task-file $new1 --append-system-prompt-file $terms1 --env COS_TERMS=$(digest "$terms1") --env LEDGER_DIR=$LEDGER_DIR --env LEDGER_AS=r --env PATH=$root/shims:$PATH --env COS_ROLE=lead --env COS_PROFILE=lead --settings $psettings --disallowed-tools" "$tmp/log" ||
  fail "recover rerun: launch $(cat "$tmp/log")"
[[ $(jq -r .fields.profile "$tmp/tasks/r.json") == lead ]] || fail "recover rerun: profile not recorded: $(jq -c .fields "$tmp/tasks/r.json")"
[[ $(jq -r .fields.brief "$tmp/tasks/r.json") == "$new1" ]] || fail "recover: brief field not set"
[[ $(tail -n 1 "$tmp/log") == "ledger say r recovered: $new1" ]] || fail "recover: no recovered line: $(cat "$tmp/log")"
[[ $(git -C "$repo" worktree list | grep -c feat-r) == 1 ]] || fail "recover: made a worktree"

: >"$tmp/workers"
recover >/dev/null || fail "second recover: exited $?"
[[ $(jq -r .fields.brief "$tmp/tasks/r.json") == "$rbrief.recover-2.md" ]] || fail "second recover: brief field"
[[ $(grep -c '^## Where you are' "$rbrief.recover-2.md") == 1 ]] || fail "second recover: nested the first"
grep -qF -- "- #99 T driver: recovered: $new1" "$rbrief.recover-2.md" || fail "second recover: lacks the first recovery"
jq '.fields.mode = "codemode"' "$tmp/tasks/r.json" >"$tmp/r.cm" && mv "$tmp/r.cm" "$tmp/tasks/r.json"
refuses "recover --code-mode" "cos-start: $usage" --recover r --code-mode
refuses "recover --requires" "cos-start: $usage" --recover r --requires no-comments
refuses "recover --check" "cos-start: $usage" --recover r --check "make test"
: >"$tmp/workers"
rm -f "$tmp/log"
recover >/dev/null || fail "code mode recover: exited $?"
new3="$rbrief.recover-3.md"
grep -qF -- "--task-file $new3 --append-system-prompt-file $rbrief.recover-3.terms.md --env COS_TERMS=$(digest "$rbrief.recover-3.terms.md") --env LEDGER_DIR=$LEDGER_DIR --env LEDGER_AS=r --env PATH=$root/shims:$PATH --env COS_ROLE=lead --env COS_PROFILE=lead --env CLAUDE_CODE_EXPERIMENTAL_CODE_MODE=1 --settings $psettings --disallowed-tools" "$tmp/log" ||
  fail "code mode recover: launch $(cat "$tmp/log")"
[[ $(grep -c '^## Terms' "$rbrief.recover-3.terms.md") == 1 ]] || fail "code mode recover: terms not once"
ends_with_addendum "$rbrief.recover-3.terms.md" || fail "code mode recover: terms $(cat "$rbrief.recover-3.terms.md")"
grep -q '^## Terms' "$new3" && fail "code mode recover: brief holds the terms"
touch "$tmp/old-rex"
: >"$tmp/workers"
rm -f "$tmp/log"
recover >/dev/null 2>&1 || fail "old rex recover: exited $?"
new4="$rbrief.recover-4.md"
grep -q -- --append-system-prompt-file "$tmp/log" && fail "old rex recover: passed the flag: $(cat "$tmp/log")"
[[ ! -e $rbrief.recover-4.terms.md && $(grep -c '^## Terms' "$new4") == 1 ]] || fail "old rex recover: terms not once in the brief"
ends_with_addendum "$new4" brief || fail "old rex recover: brief $(cat "$new4")"
# --recover takes the profile from the task too, before the code-mode terms, and refuses --profile; a task recorded as
# poteto, the lead's old name, recovers as the lead and records it.
rm "$tmp/old-rex"
jq '.fields.profile = "poteto"' "$tmp/tasks/r.json" >"$tmp/r.p" && mv "$tmp/r.p" "$tmp/tasks/r.json"
refuses "recover --profile" "cos-start: $usage" --recover r --profile poteto
: >"$tmp/workers"
recover >/dev/null || fail "profile recover: exited $?"
terms5="$rbrief.recover-5.terms.md"
[[ $(grep -cxF -- "$profile_heading" "$terms5") == 1 ]] || fail "profile recover: terms $(cat "$terms5")"
[[ $(grep -cxF -- '## Lead terms' "$terms5") == 1 ]] || fail "profile recover: lead-only terms not once"
grep -qF -- "$pstack/skills/poteto-mode/SKILL.md" "$terms5" || fail "profile recover: no plugin path"
[[ $(grep -cxF -- "$skill_line" "$terms5") == 1 ]] || fail "profile recover: skill not inlined once: $(cat "$terms5")"
ends_with_addendum "$terms5" || fail "profile recover: the code-mode terms are not last"
grep -qF -- "--model claude-opus-5-5 --effort medium" "$tmp/log" || fail "profile recover: not the profile's harness: $(cat "$tmp/log")"
grep -qF -- "--settings $psettings" "$tmp/log" || fail "profile recover: no settings: $(cat "$tmp/log")"
[[ $(jq -r .fields.profile "$tmp/tasks/r.json") == lead ]] || fail "profile recover: profile not recorded as lead"
grep -qF -- "--env COS_TERMS=$(digest "$terms5") " "$tmp/log" || fail "profile recover: launched without its digest"
same_terms r "$terms5" || fail "profile recover: cos terms renders other terms: $(hook r 0123456789abcdef)"
# --recover keeps the task's harness and refuses --harness and --why; a task with no model and effort recorded (one
# started before cos recorded them) relaunches on its harness and records them.
refuses "recover --harness" "cos-start: $usage" --recover r --harness claude:fable
refuses "recover --why" "cos-start: $usage" --recover r --why trial
[[ $(jq -r '"\(.fields.model) \(.fields.effort)"' "$tmp/tasks/r.json") == "claude-opus-5-5 medium" ]] ||
  fail "recover: no model and effort recorded: $(jq -c .fields "$tmp/tasks/r.json")"
jq '.fields.harness = "claude:sonnet:low" | del(.fields.model, .fields.effort)' "$tmp/tasks/r.json" >"$tmp/r.p" && mv "$tmp/r.p" "$tmp/tasks/r.json"
: >"$tmp/workers"
rm -f "$tmp/log"
recover >/dev/null || fail "harness recover: exited $?"
grep -qF -- "--model claude-sonnet-5-5 --effort low --permission-mode" "$tmp/log" || fail "harness recover: $(cat "$tmp/log")"
grep -qF -- "model=claude-sonnet-5-5 effort=low owner=" "$tmp/log" || fail "harness recover: model and effort not recorded: $(cat "$tmp/log")"
# The model ID and effort the task recorded win over its harness's alias.
jq '.fields.harness = "claude:opus:medium" | .fields.model = "claude-sonnet-5-5" | .fields.effort = "low"' "$tmp/tasks/r.json" >"$tmp/r.p" &&
  mv "$tmp/r.p" "$tmp/tasks/r.json"
: >"$tmp/workers"
rm -f "$tmp/log"
recover >/dev/null || fail "recorded model recover: exited $?"
grep -qF -- "--model claude-sonnet-5-5 --effort low --permission-mode" "$tmp/log" || fail "recorded model recover: $(cat "$tmp/log")"
# --recover takes the permission mode from the task's profile.
jq '.fields.profile = "autolead"' "$tmp/tasks/r.json" >"$tmp/r.p" && mv "$tmp/r.p" "$tmp/tasks/r.json"
: >"$tmp/workers"
rm -f "$tmp/log"
recover >/dev/null || fail "auto recover: exited $?"
grep -qF -- "--model claude-sonnet-5-5 --effort low --permission-mode auto --task-file" "$tmp/log" || fail "auto recover: $(cat "$tmp/log")"
# --recover keeps the task's account, whatever COS_LEAD_CONFIG its caller has, and refuses --account; a task with
# none recorded (one started before accounts) takes the caller's.
refuses "recover --account" "cos-start: $usage" --recover r --account work
jq --arg a "$HOME/.claude-work" '.fields.account = $a' "$tmp/tasks/r.json" >"$tmp/r.p" && mv "$tmp/r.p" "$tmp/tasks/r.json"
for caller in "" "$tmp/other config"; do
  : >"$tmp/workers"
  rm -f "$tmp/log"
  COS_LEAD_CONFIG=$caller recover >/dev/null || fail "work recover ($caller): exited $?"
  grep -qF -- "--env CLAUDE_CONFIG_DIR=$HOME/.claude-work --" "$tmp/log" && ! grep -qF "other config" "$tmp/log" ||
    fail "work recover ($caller): $(cat "$tmp/log")"
done
jq '.fields.account = "default"' "$tmp/tasks/r.json" >"$tmp/r.p" && mv "$tmp/r.p" "$tmp/tasks/r.json"
: >"$tmp/workers"
rm -f "$tmp/log" "$tmp/config"
COS_LEAD_CONFIG="$tmp/other config" CLAUDE_CONFIG_DIR="$tmp/chief config" recover >/dev/null || fail "default recover: exited $?"
! grep -q CLAUDE_CONFIG_DIR "$tmp/log" && [[ $(sort -u "$tmp/config") == none ]] ||
  fail "default recover: launched with a config dir: $(cat "$tmp/log" "$tmp/config")"
jq 'del(.fields.account)' "$tmp/tasks/r.json" >"$tmp/r.p" && mv "$tmp/r.p" "$tmp/tasks/r.json"
: >"$tmp/workers"
rm -f "$tmp/log"
COS_LEAD_CONFIG="$tmp/other config" recover >/dev/null || fail "recover, no account: exited $?"
grep -qF -- "--env CLAUDE_CONFIG_DIR=$tmp/other config --" "$tmp/log" || fail "recover, no account: $(cat "$tmp/log")"
# An unknown mode refuses --recover of a lost conversation (no rex-agents record with a conversation) before
# wt-impl refreshes the worktree; one whose record holds a conversation is refreshed and resumes with its flags.
jq '.fields.profile = "badmode" | .fields.owner = "claude-code:old-chief"' "$tmp/tasks/r.json" >"$tmp/r.p" && mv "$tmp/r.p" "$tmp/tasks/r.json"
printf '.env\n' >"$repo/.worktreeinclude"
echo root-new >"$repo/.env"; echo wt-old >"$rwt/.env"; touch -t 202601010000 "$rwt/.env"
: >"$tmp/workers"
rm -f "$tmp/log"
err=$(recover 2>&1 >/dev/null) && fail "recover, unknown mode: exited 0"
[[ $err == "cos-start: profile badmode: unknown permission_mode 'yolo': use one of acceptEdits, auto, bypassPermissions, dontAsk, manual, plan" ]] ||
  fail "recover, unknown mode: stderr $err"
[[ $(cat "$rwt/.env") == wt-old ]] || fail "recover, unknown mode: refreshed the worktree"
grep -q -e '^wt-impl' -e '^ledger' "$tmp/log" && fail "recover, unknown mode: changed state: $(cat "$tmp/log")"
old_key=$(printf '%s' claude-code:old-chief | shasum -a 256 | cut -c 1-16)
mkdir -p "$HOME/.local/state/rex-agents/workers/$old_key"
echo '{"kind": "claude", "id": "conv-r"}' >"$HOME/.local/state/rex-agents/workers/$old_key/r.json"
touch "$tmp/resumable"
: >"$tmp/workers"
[[ $(recover 2>&1 | tail -n 1) == "cos-start: rex-agents resume reopened r: nothing to recover" ]] || fail "recover, unknown mode: not resumed"
[[ $(cat "$rwt/.env") == root-new ]] || fail "recover, unknown mode: resumed without the refresh"
# A record on another model than the task's is relaunched, not resumed, so the unknown mode refuses before the refresh.
echo '{"kind": "claude", "id": "conv-r", "model": "claude-opus-5-5", "effort": "medium"}' >"$HOME/.local/state/rex-agents/workers/$old_key/r.json"
echo wt-old >"$rwt/.env"; touch -t 202601010000 "$rwt/.env"
: >"$tmp/workers"
err=$(recover 2>&1 >/dev/null) && fail "recover, unknown mode, another model: exited 0"
[[ $err == "cos-start: profile badmode: unknown permission_mode 'yolo': use one of acceptEdits, auto, bypassPermissions, dontAsk, manual, plan" ]] ||
  fail "recover, unknown mode, another model: stderr $err"
[[ $(cat "$rwt/.env") == wt-old ]] || fail "recover, unknown mode, another model: refreshed the worktree"
rm "$tmp/resumable" "$HOME/.local/state/rex-agents/workers/$old_key/r.json"
# A task with no owner resumes as the caller, so the caller's record decides.
jq 'del(.fields.owner)' "$tmp/tasks/r.json" >"$tmp/r.p" && mv "$tmp/r.p" "$tmp/tasks/r.json"
my_key=$(printf '%s' claude-code:chief-conv | shasum -a 256 | cut -c 1-16)
mkdir -p "$HOME/.local/state/rex-agents/workers/$my_key"
echo '{"kind": "claude", "id": "conv-r"}' >"$HOME/.local/state/rex-agents/workers/$my_key/r.json"
touch "$tmp/resumable"
: >"$tmp/workers"
[[ $(recover 2>&1 | tail -n 1) == "cos-start: rex-agents resume reopened r: nothing to recover" ]] || fail "recover, unknown mode, no owner: not resumed"
rm "$tmp/resumable" "$HOME/.local/state/rex-agents/workers/$my_key/r.json"
# A deleted profile still lets --recover reopen a resumable conversation.
jq '.fields.profile = "deleted"' "$tmp/tasks/r.json" >"$tmp/r.p" && mv "$tmp/r.p" "$tmp/tasks/r.json"
touch "$tmp/resumable"
: >"$tmp/workers"
[[ $(recover 2>&1 | tail -n 1) == "cos-start: rex-agents resume reopened r: nothing to recover" ]] || fail "recover, deleted profile: not resumed"
rm "$tmp/resumable"
# --recover of a poteto lead last launched on Sol relaunches it on Codex, with the lead's terms on Codex (its Codex
# overlay, as cos terms renders them); so does a poteto-sol lead that recorded no harness, model or effort.
cp "$tmp/tasks/r.json" "$tmp/r.keep"
jq '.fields += {profile: "poteto", model: "gpt-6.2-sol", effort: "high"}' "$tmp/r.keep" >"$tmp/tasks/r.json"
printf '%s\n' "$rwt" >"$tmp/plugin-cwd"
: >"$tmp/workers"
dry=$(CODEX_HOME="$tmp/codex settings" recover --dry-run) || fail "recover, poteto on Sol: dry run exited $?"
grep -qF -- "/terms.py lead --parent me/cos-chief-home --profile lead --harness codex:gpt-6.2-sol:high --worktree " <<<"$dry" ||
  fail "recover, poteto on Sol: not the lead's terms on Codex: $dry"
grep -qF -- "--model gpt-6.2-sol --effort high --task-file" <<<"$dry" && grep -qF -- "--append-system-prompt-file" <<<"$dry" ||
  fail "recover, poteto on Sol: launch $dry"
jq '.fields += {profile: "poteto-sol"} | del(.fields.harness, .fields.model, .fields.effort)' "$tmp/r.keep" >"$tmp/tasks/r.json"
dry=$(CODEX_HOME="$tmp/codex settings" recover --dry-run) || fail "recover, poteto-sol: dry run exited $?"
grep -qF -- "/terms.py lead --parent me/cos-chief-home --profile lead --harness codex:gpt-6.2-sol:high --worktree " <<<"$dry" &&
  grep -qF -- "--model gpt-6.2-sol --effort high --task-file" <<<"$dry" ||
  fail "recover, poteto-sol: launch $dry"
jq '.fields.profile = "trial"' "$tmp/r.keep" >"$tmp/tasks/r.json"
# --recover reruns wt-impl from the root first: a stale include copy refreshed; a newer worktree copy,
# a tracked file and an uncommitted edit kept; a failed wt-impl only warns.
printf '.env\n.secret\n' >"$repo/.worktreeinclude"
echo root-new >"$repo/.env"; echo wt-old >"$rwt/.env"; touch -t 202601010000 "$rwt/.env"
echo root-old >"$repo/.secret"; touch -t 202601010000 "$repo/.secret"; echo wt-new >"$rwt/.secret"
echo v1 >"$rwt/t.txt"; gitc add t.txt; gitc commit -q -m t; echo edit >"$rwt/t.txt"
head_before=$(git -C "$rwt" rev-parse HEAD)
: >"$tmp/workers"
rm -f "$tmp/log"
recover >/dev/null || fail "include recover: exited $?"
[[ $(head -1 "$tmp/log") == "wt-impl feat-r in $repo" ]] || fail "include recover: log $(cat "$tmp/log")"
[[ $(cat "$rwt/.env") == root-new ]] || fail "include recover: stale copy kept: $(cat "$rwt/.env")"
[[ $(cat "$rwt/.secret") == wt-new ]] || fail "include recover: newer copy replaced: $(cat "$rwt/.secret")"
[[ $(cat "$rwt/t.txt") == edit && $(git -C "$rwt" rev-parse HEAD) == "$head_before" ]] ||
  fail "include recover: tracked file or edit moved"
: >"$tmp/workers"
grep -qxF "cd $(printf '%q' "$repo") && wt-impl feat-r" <<<"$(recover --dry-run)" || fail "include recover: dry run lacks the refresh"
touch "$tmp/wt-down"
recover >/dev/null 2>"$tmp/err" || fail "recover, wt-impl fails: exited $?"
[[ $(head -1 "$tmp/err") == "cos-start: wt-impl did not refresh $rwt: wt: fetch origin/feat-r failed" ]] ||
  fail "recover, wt-impl fails: stderr $(cat "$tmp/err")"
rm "$tmp/wt-down"
# A retired recorded model stops --recover before the refresh and any resume (a resume reruns its model too), and asks
# the human which harness to relaunch on, once per key; --dry-run asks nothing.
jq '.fields.model = "claude-3-opus-20240229" | .fields.effort = "high"' "$tmp/tasks/r.json" >"$tmp/r.p" && mv "$tmp/r.p" "$tmp/tasks/r.json"
gone="claude-3-opus-20240229 is retired, so the relaunch of r stopped; reply with the harness to relaunch on, then the chief sets model= and effort= on the task and reruns cos start --recover r"
touch "$tmp/resumable"
: >"$tmp/workers"
rm -f "$tmp/log"
status=0
err=$(recover --dry-run 2>&1 >/dev/null) || status=$?
[[ $status -eq 1 && $err == "cos-start: $gone" && ! -e $tmp/log ]] || fail "retired model, dry run: exited $status with '$err', ran $(cat "$tmp/log" 2>/dev/null)"
status=0
err=$(recover 2>&1 >/dev/null) || status=$?
[[ $status -eq 1 && $err == "cos-start: $gone" ]] || fail "retired model: exited $status with '$err'"
[[ $(cat "$tmp/log") == "ledger ask r $gone --to human --key model-unavailable:r:claude-3-opus-20240229" ]] ||
  fail "retired model: want only the ask, ran $(cat "$tmp/log")"
# A deleted profile stops it too: the model is checked before the profile is read.
jq '.fields.profile = "deleted"' "$tmp/tasks/r.json" >"$tmp/r.p" && mv "$tmp/r.p" "$tmp/tasks/r.json"
: >"$tmp/workers"
rm -f "$tmp/log"
status=0
err=$(recover 2>&1 >/dev/null) || status=$?
[[ $status -eq 1 && $err == "cos-start: $gone" ]] || fail "retired model, deleted profile: exited $status with '$err'"
[[ $(cat "$tmp/log") == "ledger ask r $gone --to human --key model-unavailable:r:claude-3-opus-20240229" ]] ||
  fail "retired model, deleted profile: want only the ask, ran $(cat "$tmp/log")"
jq '.fields.profile = "trial"' "$tmp/tasks/r.json" >"$tmp/r.p" && mv "$tmp/r.p" "$tmp/tasks/r.json"
# Once the chief sets the human's pick on the task, a conversation whose rex-agents record runs another model or effort
# is relaunched on the task's, not resumed (a resume reruns the record's); one on the task's resumes.
jq '.fields.model = "claude-sonnet-5-5" | .fields.effort = "low"' "$tmp/tasks/r.json" >"$tmp/r.p" && mv "$tmp/r.p" "$tmp/tasks/r.json"
mkdir -p "$HOME/.local/state/rex-agents/workers/$my_key"
echo '{"kind": "claude", "id": "conv-r", "model": "claude-3-opus-20240229", "effort": "high"}' >"$HOME/.local/state/rex-agents/workers/$my_key/r.json"
: >"$tmp/workers"
rm -f "$tmp/log"
out=$(recover) || fail "another model recover: exited $?"
grep -qxF "cos-start: r's conversation runs claude-3-opus-20240229 at effort high, not the task's claude-sonnet-5-5 at effort low: relaunching it, not resuming it" <<<"$out" ||
  fail "another model recover: no reason: $out"
grep -q '^rex-agents resume' "$tmp/log" && fail "another model recover: resumed: $(cat "$tmp/log")"
grep -qF -- "--model claude-sonnet-5-5 --effort low --permission-mode" "$tmp/log" || fail "another model recover: $(cat "$tmp/log")"
echo '{"kind": "claude", "id": "conv-r", "model": "claude-sonnet-5-5", "effort": "low"}' >"$HOME/.local/state/rex-agents/workers/$my_key/r.json"
: >"$tmp/workers"
[[ $(recover 2>&1 | tail -n 1) == "cos-start: rex-agents resume reopened r: nothing to recover" ]] || fail "same model recover: not resumed"
rm "$tmp/resumable" "$HOME/.local/state/rex-agents/workers/$my_key/r.json"
echo "cos-start: ok"
