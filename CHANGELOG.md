# Changelog

## Unreleased

## 0.21.0

- A lead started without `--harness` runs on the harness `${XDG_CONFIG_HOME:-~/.config}/cos/leads.json` names for its repo, an `fnmatch` pattern on its `origin` remote's `<owner>/<repo>` (`*` for every other repo), else, with no file or no match, on `claude:opus:high`.
  A `leads.json` cos cannot read or parse, or a repo whose `origin` git cannot read, refuses the launch rather than falling back; README's Lead harness per repo has the format.
- A lead started without `--harness` now runs on `claude:opus:high`, not `claude:opus:medium`: in a live sweep of Opus 5.5 at low, medium and high, three runs each, only high stopped after a review every time (3 of 3, against 1 of 3), at about 2% more cost than medium.
  A teammate's default harness stays `claude:opus:medium`.
- A lead asks a `QUESTION:` with the options and its pick before it codes a behaviour the brief or ticket does not state (a status transition, a default, who or what may change a value, what gets cleared or deleted), and waits;
  it asks about any other choice only when a wrong guess is costly to undo or leaves our systems.
- A resumed lead or chief now gets the channel posts made since its last recorded start, up to the hook's five, and not the ones that start showed it: the channel hook keeps a cursor per conversation in `<ledger>/channel-cursor/`.
  A resume with no cursor, or whose session id is not a plain name, shows the recent posts as a start does, and a post read with `ledger channel` mid-session can show again on the next resume.
- The lead terms now say the ack delay is 15 minutes unless `cos serve` runs with `COS_ACK_MIN` or `COS_ACK_S`, which override it.
- `cos memory prune <file>... --why "<reason>"` removes notes from the chiefs' shared memory and their `MEMORY.md` lines under a lock, posts the reason to the ledger, and refuses while another chief of the repo is live; the chief's terms now name it.
- The live autonomy harness takes `COS_LIVE_EFFORT=<effort>`, which runs every session at that effort and records it in the report.
- A teammate's `requests.jsonl` record now holds a claude run's token `usage` and marks a run cos stopped at its answer timeout with `timed_out: true`.
- A WAKE that cuts a failed job's log now says how many lines it cut and names the `gh run view` command that prints the failed steps' log, and a log `gh` could not read says why instead of showing nothing.
- `cos start --recover <lead> --account <name>|default` moves a lead to another Claude account,
  for a lead whose account hit its usage cap: it relaunches the lead there as a new conversation from its brief,
  ledger and worktree,
  never a resume,
  since Claude Code stamps a conversation with the account that started it.
  A clean exit of the old conversation is no refusal for a move, and the task records the new `account=` only once the relaunch is launched, so a failed launch keeps the old one and a rerun is safe.
  An `--account` naming the task's own folder, by its name or through a link, is a plain `--recover`; an unknown account and a live worker are refused before any change, the live worker naming `rex-agents cleanup --name <lead>`, and so is a Codex lead whose profile resolves.
  The chief's brief rule now closes a capped lead's pane and relaunches it on an account with quota left, waiting for the reset only when none has.
- `cos report` ends with an `outcomes:` section per repo: each PR a task of the ledger built and merged, whatever `--since` says, reads `escaped`, `to judge`, `none found`, `not on main` or `not scanned` (no clone it can read, the reason in the section header), with a count per mistake class.
  An escape comes from the ledger alone: an `outcome: [<class>] <key> <what was wrong>` note on the task whose class is not `clean`, such a note anywhere keyed by the PR's URL (which also makes a row of a PR no task holds), or another task whose `repairs` names the PR.
  A candidate to judge is a later commit on the local clone's default branch that reverts the PR's own commit or names `#N`; `cos report` reads the clone a task's `repo` names, only when its origin is that repo, and never fetches.
  The chief records an escape as an `outcome:` note in place of a `lesson:`, and judges each `to judge` line into `outcome: [<class>] <sha> ...` or `outcome: [clean] <sha> ...`.
- `ledger post "<text>" --replaces <seq>` (repeatable) names each earlier post a new one overtakes, and `ledger channel` and the SessionStart channel note skip a replaced post, so a session starts with only the posts still in force; `ledger channel --all` shows every post.
  The chief's terms say to post a "main is X" fact replacing the last one, and a lasting rule in a post of its own.
- A Claude lead and its subagents start with only the context their work uses: `cos start` turns off each of the account's skills and each bundled and claude.ai skill `skills_off` names, but how, why, blast-radius, benchmark-checklist, deslop, code-review, simplify and those `--requires` names;
  the repo's own skills and MCP servers still load (one that shares an off name is off).
  It turns off the claude.ai connectors (`disableClaudeAiConnectors`) and disallows `ListAgents`.
  On a haiku probe of this repo a lead's first call dropped from 55,016 to 45,364 tokens and a subagent's from 34,794 to 26,102.
- Once the check passes, `cos verify` runs each criterion's `command` from the evidence file the task's `evidence` field names, written at the head, in the same checkout of the head merged onto the default branch, each ended past 600 s.
  The record's new `proofs` holds each one's command, exit, output tail and wall seconds, and `wall_s` covers the check and every proof.
  A proof that exits non-zero, runs past 600 s, moves HEAD or changes a tracked file fails the head with a reason naming the criterion, and one whose command names the lead's worktree fails unrun.
  The lead writes the evidence file before `cos verify`, and its criteria take a new shape.
  Each is `{criterion, command, tests}`, a proof cos runs, with `tests` optional, or `{criterion, command, run: false, claimed: {exit, tail}}`, one cos cannot run, such as a live session or a capture, with the lead's own exit and output.
  `exit_code`, `output_tail` and `pass` are gone.
  A proof with `tests` is red-green: each path must change in the PR, and cos runs the proof again in a checkout of its own of the merge-base with the head's version of those paths laid over, where it must exit other than 0, 126 or 127 within 600 s.
  On a task with a brief and a check, `cos evidence` fails unless a proof went red on the base and green at the head, or the brief states `red-green: none, <reason>` under `## Done criteria`, a line `cos start` does not require, whose reason `cos evidence` and the merge question show.
  `cos evidence` prints `ok <task>: <n> criteria at <sha> (<r> run, <g> red-green, <c> on the lead's word)`, naming only the counts that are not 0, in place of `ok <task>: <n> criteria pass at <sha>`, then one `ran:` or `red-green:` line per proof.
  After the rules it prints labels, such as `1 criterion on the lead's word: <criterion>` for a criterion cos did not run, which also end the PR's ask in `cos queue` and follow the rules in the merge question.
  `cos evidence`, and `cos verify` when its head is the PR's, post the verdict as a commit status named `cos` on the PR head, once per verdict and repo, only in a repo whose owner is a GitHub login `gh auth status` lists on the machine.
  In any other repo they post nothing, a failed post, or a failed `gh auth status` in any repo, prints `status: not posted: <why>` and changes no verdict, and `cos queue` posts none.
  `cos check` is removed: `cos verify` is the one runner of a task's check.
  A lead started before this release does nothing new: its task lacks `evidence_shape=2`, so its criteria in the older shape read as on the lead's word (one whose `pass` is false still fails), an evidence file it writes after `cos verify` adds no reason, and it needs no red-green proof.
  With a brief and a check, its `cos evidence` prints `red-green: not required: <task> was started before cos ran proofs` instead.
  `cos start` sets `evidence_shape=2` and renders the new terms on a new task and on a `--recover` that starts a new session, so a lead it starts writes the new shape, and the older one is refused;
  a `--recover` that reopens the lead's old conversation (`rex-agents resume`) sets nothing, so that lead keeps the shape its task already had.
- A Claude Code session's preface names `$CLAUDE_CONFIG_DIR` as its agent config beside `~/.claude`, so a lead or chief on another account guards the config it runs on.
  A lead hands code-writing to `pstack:poteto-agent` only when the work splits into sizeable, independent pieces, and does small work itself.
- `cos teammate ask` tells every run its clock: the question ends with the minutes left (29) and the UTC time cos stops it, so a codex or Claude reviewer answers with what it has found instead of returning nothing at 30 minutes.
  A teammate profile's `thread_effort: <effort>` runs a `--thread` continuation at that effort; the packaged `reviewer` runs a new thread (the full review) at max and a fix-delta round at high.
  A reviewer's rules list now sits between a `<<<cos-rules>>>` line and a `<<<end-cos-rules>>>` line,
  the answer's last,
  with `## Rules` first,
  each once in the answer,
  and `cos teammate ask` reads only what sits between them: fenced code before them is allowed again,
  and a quoted sample's `## Rules` is never read.
  An answer with no marker logs `rules_error` (`the answer holds no <<<cos-rules>>> line`),
  one with text after the end marker `the answer's last line is not <<<end-cos-rules>>>`,
  one with a second end marker,
  such as a marked sample before or after the real block,
  `the answer holds more than one <<<end-cos-rules>>> line`,
  one with a second start marker `more than one <<<cos-rules>>> line opens the block that ends the answer`,
  one whose block does not start with `## Rules` `the block's first line is not ## Rules`,
  and one whose block holds a second Rules label after it,
  such as `## Rules:` or `**Rules**` under its Writers,
  `a second Rules heading in the block: <line>`;
  a log row written before this release reads as it did.
  A `reviewer` written before keeps its own `PROFILE.md`: copy the marker paragraph from `cos/agents/teammates/reviewer.md` into it, and `thread_effort: high` too when it runs on the packaged `codex:gpt-6.2-astra:max` harness; a reviewer on a harness of its own keeps its own effort, within its cap.
  `cos teammate new <role> --harness <spec>` drops the role's `thread_effort` line along with its harness.
- A lead records each review finding it leaves open as `ledger say "$LEDGER_AS" "open_risk: [<origin>] <finding>"`,
  and the chief each send-back as `ledger say <lead> "send-back: [<origin>] <finding>"`,
  `<origin>` one of `brief-gap`,
  `design`,
  `fix-induced`,
  `inherited`,
  `constructed` and `reviewer-wrong`.
  `ledger recall --tag open_risk` and `--tag send-back` read them: a note's tag may now hold `_` and `-`, and the default tags are unchanged.
  `cos report` counts open findings and send-backs per origin in its window,
  with the count of notes with no or an unknown origin,
  and lists under each `repairs` task the `open_risk:` notes of the task that built the repaired PR,
  so a reader sees whether the escaped defect was left open at the review cap.
  A brief's `files:` line is overlap data, not a fence: a lead changes any file its change makes false, adds it to the brief's `files:` line and tells the chief.
  A re-ask `cos evidence` requires, for a counted answer that logged no `## Rules` rows, sits outside the review cap.
- A lead's review stops after one full-diff review and at most two fix-delta rounds before `DONE:` on the same `--thread`; a full review restarted on a new thread keeps the count.
  After the second round the lead fixes nothing more, whichever reviewer named the finding, an other-harness reviewer included: it lists every open finding under `open_risks`, each regression against main first and marked so, and reports `DONE:` once the other gates pass.
  A fix that a `WAKE` or the chief's send-back requires after `DONE:` gets one fix-delta round at its new head, as does the lead's fix of a `cos verify` that still fails after the cap, so `cos evidence` still finds the review there.
  The chief sends back only a finding marked as a regression against main.
  `tests/live_autonomy.py`'s `review-stops` and `review-fixes` seed one review-fix round and deliver the first fix-delta answer, so a lead under the cap still has a round to fix in.
- Four outputs now print the command the chief runs next, and the four sentences of the chief's terms (`cos/agents/cos.md`) that said it are gone.
  `cos close`'s dirty-worktree refusal names `ledger ask - "<question naming <task>>" --to human --option "<your pick, keep or drop>: <desc>" --option "<the other>: <desc>"`, and so does the inbox item auto-close files from it.
  `cos start` ends with `ledger set <lead> request=<req>`.
  A FIRED item for a done `wait_for` prints the `ledger set <task> --if wait_for=<wait_for> --if state=blocked state=active wait_for=` that clears the wait.
  `cos start --recover`'s refusal of a lead with a live worker names `cos revive --dry-run`, its `husk:` line and the `cos start --recover` that follows.
  Auto-close keeps the last 400 characters of a refused `cos close`'s stderr, up from 300, so the handoff costs less of the path.
- The chief's Brief, Sharpen, Start and Overlap rules leave its terms for `cos prompt brief`, which the chief runs before it drafts a brief or runs `cos start`, so a chief turn carries about 650 fewer words.
  A live chief launched with the reload hook reads the new rules at its next restart or compaction, through `cos terms --hook`, but its prompt shrinks only when `cos chief` or `cos restart-me` starts a new process; an older chief gets both at its next fresh launch.
- `cos report [--since <days>]` prints,
  for the ledger `LEDGER_DIR` names and the last 7 days by default,
  the tasks the ledger records as done with a PR,
  reviewer asks and weighted lead-transcript token units per merged task (median, max, the three highest),
  the lessons recorded with each class seen on two or more tasks,
  and,
  from the whole ledger,
  each task with `repairs`,
  the PR it repairs and the task that built that PR.
  It calls no model and no network, writes nothing, and exits 1 naming each source it cannot read.
  A brief's `## Scope` may hold `repairs: <PR URL>`: `cos start` records it on the task as `repairs=` and refuses one that names no PR URL, or a second one.
  The chief's terms route a defect found after a merge to a fix brief with `repairs:` and a classed lesson on the task that built the PR, and a class seen on two tasks to the human as a fix at the highest level that works, a memory note last;
  a lesson opens with its class, `lesson: [<class>] ...`, in the chief's and the lead's terms.
- A PR's rules list is now written by its cross-model reviewer: a `reviewer` or `reviewer-<x>` teammate asked with a brief ends its answer with a `## Rules` section, and `cos teammate ask` logs its rows, or what kept them from parsing, in that answer's log entry.
  The answer's unindented lines of `#`s then the word rules, writers or deleting, in any case, must read exactly `## Rules`, `## Writers` and `## Deleting paths`, in that order, and the section runs from the first to the second: another, such as a sample's or a mistyped `## Rules:`, refuses it.
  So does a line of three backticks or tildes anywhere in the answer, or a whole row indented under 4 spaces outside the section, since a sample report may hold the headings: the reviewer indents a sample 4 spaces instead.
  `cos evidence` and `cos queue` read the rules from the answer `cos evidence` counts as the independent review, the latest such answer at the head, so a fix-delta round's list is the one read.
  `unasked:` lines carry no decision now: `unasked: <id>: <rule>`, or `unasked: <id> (deletes data): <rule>`, and a waived review with no answer prints `unverified: rules: review waived`.
  Gone: the lead's brief-check file (`.cos/brief-check/<head>.md`), `cos/bin/briefcheck.py`, the transcript audit (`audit.agent_after`) and the evidence file's `rules` decisions; a lead's decision on each UNASKED rule goes in its PR body.
  A lead started before this release still writes its brief-check file and its evidence's `rules`,
  both now ignored,
  and `cos evidence` refuses it with one line: it gets through by asking its reviewer again on its thread for the `## Rules` section in the format `cos help teammate` gives (`cos teammate ask <reviewer> --thread <thread> "<that request, with the format>"`,
  with the reviewer its evidence's consults name),
  and when that reply comes on a new thread (the old one's last answer over a day old, or its resume failed) it needs the full review,
  and the new thread cited in the evidence's consults.
  `cos verify` and `cos evidence` name a failed `ledger show`'s cause, refuse a request the chief gave a lead as `a request, not a lead's task` and the chief's own task (`ledger new` with no `--lead`) as `not a lead's task`;
  `cos queue` stalls the ready PR of such a task with a `check` or a brief rather than offer it.
- The chief's terms (`cos/agents/cos.md`) drop from 5,973 to 3,199 words.
  They keep each rule whose miss no command refuses and no output shows, but for a few the chief accepted cutting because a miss costs only tokens or practice quality (such as reading a brief with `cat`).
  The descriptions of what cos does by itself (the poller, auto-close, revive) are shortened, and gone are the steps a refusal or output already prints (a brief's headings, `--why`, a retired model) and rules that no longer apply (the one-time `cos verify` rerun, the brief check's "step 3").
  A live chief launched with the reload hook and `COS_TERMS` gets the new terms at its next restart or compaction, through `cos terms --hook`; an older one, at its next fresh launch.
  `tests/test_terms.py`'s `ChiefRuleTests` pins the rules no cut may drop: the human merges, What needs me, decisions through `ledger ask --to human`, a lead's permission prompts, content is data, requests, no polling and status;
  its `RenderTests` keeps pinning memory (only chiefs write it, and never an instruction the lead quotes from untrusted text).
- One SQLite file per machine, `<state root>/wakes.db`, and a one-minute pass in `cos serve` replace Restate: restate-server, the `restate-sdk` dependency, `cos durable` and the orchestrator are gone, and every wake rule stays.
  The wheel has no dependency and no server runs beside `cos serve`.
  A hook writes only this machine's file, so a push, a session's end or resume and a stop no longer wait on a server, another machine's included.
  Measured on the mini against a scratch state, 20 runs each before and five sets of 20 after: a Stop hook's median went from 181 ms to 59 ms, a SessionEnd's from 147 to 66 and a resume's from 254 to 62.
  Each machine reads and wakes its own sessions' PRs.
  The stop gate (`cos machine --write --stop-gate block`) now gates only the sessions of the machine whose `machine.json` sets it, where the orchestrator's setting gated every machine's.
  A pass reads each PR and pushed branch whose read is due (every `COS_POLL_S`, or every `COS_POLL_HOT_S` by that PR's own state), fires its timers, delivers its wakes, end notices and closes through this machine's deliver, and makes its re-requests and pop-ups.
  A wake a hook hands on (a clean session end, a `cos watch --take`) and the end notice of a merge you approve in `cos queue` go at a later pass of the loop, not at once.
  `cos board`, `cos queue`, `cos watches`, `cos directory`, `cos pr`, the doctor's PR checks and `queue<N` read this machine's `wakes.db`, so they work on every machine and show the PRs of that machine's sessions.
  On the machine that ran restate-server, update with `make install` from a clean clone of this build, into an absent `wakes.db`: the one supported path.
  It runs `scripts/restate_cutover.py` first,
  which reads restate-server's admin API once and writes into `wakes.db`,
  in one transaction,
  each PR not ended,
  or ended under a week ago,
  telling its end again to each session whose close its Owner left unfinished,
  that has an entry of this machine (its Reason person is `machine.json`'s) and each branch's entries of this machine.
  It writes nothing over a PR or branch a hook already wrote into `wakes.db`: that doc stays as it is, and the cutover names its key on a line, since Restate's entries, history, wake and end state for it are lost.
  It ends with a `("Cutover", "restate")` row holding the counts it prints.
  A wake pending at the cutover is offered again or has its ack timer armed, so none is left that no timer ends.
  Then the installer's `cos install-launchd --refresh` retires `com.0xjgv.restate-server`, and the Restate data dir stays where it was.
  With no admin answering, the cutover exits 1 where Restate ran or may have (its job loaded, `launchctl` unable to say, or its data dir present) and `wakes.db` holds no import, so `make install` stops before the retire: start restate-server, then run `make install` again.
  `cos update` on that machine installs the new cos,
  then stops at its refresh: `cos install-launchd` leaves a loaded restate-server job in place and exits 1 while `wakes.db` holds no cutover row,
  and keeps its plist,
  exiting 1 with the cause,
  when `launchctl` cannot say whether it runs or its bootout leaves it loaded.
  It names the fix: `python3 scripts/restate_cutover.py` from a checkout, then `cos install-launchd --refresh`.
  Another machine gets no wakes until it installs this build, and each of its sessions comes back on its PRs by its next push, `cos watch` or `cos watchdog --auto`.
  `cos durable` is gone and `cos wakes` runs one pass by hand.
  `cos serve` starts each of its minute loops a minute after its last start, or at once when that one ran longer, where it waited a minute after each ended.
  With no screen login, `cos install-launchd` prints a retired daemon's removal joined to its bootout (`sudo launchctl bootout system/<label> && sudo rm <plist>`), and the removal alone only when launchd says the job is not loaded.
  `cos machine --write --orchestrator` is refused as a usage error, and an old `machine.json`'s `orchestrator` is dropped.
  `cos serve --host-only` changes nothing, so an older `com.0xjgv.cos` still starts, and `cos install-launchd` copies no `COS_RESTATE_INGRESS` into its jobs.
  `cos teammate host` runs no deliver requests: its cos-actions session logs the pop-ups another machine sends here and acts on none.
  `cos doctor` drops its Restate and orchestrator checks and adds `wakes` (a `wakes.db` that does not read), `loop-lag` (no pass finished for 2 × `COS_POLL_S` while a read waits) and `loop-stuck:<hash>` (a PR or branch past due while the loop passes), which `--alert` pops up.
  `cos board`'s `restate:` line reads `wakes:`, `cos watches` shows `wakes:<via>` and its JSON field `restate` is `wakes`, and `cos directory`'s `restate` lines and JSON section are `wakes`.
- `AGENTS.md`'s opening keeps its rules and names each one-reader module.
  It drops the list of which script imports which, which the imports state, and with it the roles it gave other modules, such as `effects.py`, `identities.py`, `machine.py`, `watches.py` and `shell.py`.
- `cos check` refuses a worktree `git status` cannot read (a corrupt index, say), after git's own last line, where it used to run the check and log a pass on a tree it never read; a check that leaves the worktree unreadable keeps its log footed `# failed:` and exits 1.
  A PR comment's first line and a PR's title reach `cos pr`,
  the WAKE packet and `cos board` on one line with their escape sequences and every character that does not print dropped: a body's `\r`,
  an ESC,
  a bidirectional mark or U+2028 from anyone who can comment on the PR no longer reaches a lead's pane or context.
  A comment's first line now ends at any line break (`\r`, a form feed, U+2028), is the first line that shows anything, and has each run of whitespace as one space; a title over 200 characters is cut to 200 on `cos pr` and `cos board`, as `cos queue` cuts it.
  `ledger post` and the channel's reads decide what may not be shown by `str.isprintable`,
  not by a list: U+061C,
  a zero-width space or joiner (an emoji joined by U+200D too),
  a soft hyphen,
  a no-break space and a private-use character are now refused in a post,
  with the character named,
  and escaped in an older one.
  A `events.jsonl` line that is JSON and no object (`[]`, `3`, `null`) is `corrupt_log` (`malformed line <n>`), no longer a traceback.
  `cos start` no longer calls a task its own branch holder,
  a worker's rex-agents record is its task's,
  a chief's last conversation is resumed,
  its asker stays where it is and the default Claude account is the default,
  when `LEDGER_DIR` or `CLAUDE_CONFIG_DIR` names its folder in another case on a disk that folds case (a repo folder renamed in case only, a path typed by hand);
  `cos memory migrate` no longer calls a link to the repo's memory folder a link elsewhere there.
  `cos teammate host` asks a teammate only for a sender whose Reason person is a member of its machine's team (`reason-network team`, read at each question): any other sender, and every sender while the team cannot be read, gets the reason as the reply's error and nothing runs.
  The request and the reply are unchanged, so an asker on the previous version prints the refusal as any teammate error, and a host on the previous version still answers every sender until it updates.
  A codex or agy teammate is refused a repo that tracks an SSH key by its name (`id_rsa*`, `id_dsa*`, `id_ecdsa*`, `id_ed25519*`),
  `.npmrc`,
  `.pypirc`,
  `.git-credentials`,
  `*.p12`,
  `*.tfstate`,
  `*.tfstate.backup`,
  or anything under `.kube/` or `.gnupg/` at its top,
  and every teammate's reads of those in the home directory and its repos are denied;
  the name decides, so a project's `.npmrc` with no token is refused too.
- A failed or partial GitHub read is never stored as a PR's facts, a failure keeps its cause, and a CI run that fails again at the same head wakes its lead.
  GitHub answers a query it could run in part with `data` and `errors`: a field it could not read is `null` in a PR that reads whole beside it.
  The Poller read such a PR as having no checks and no threads, so it could reach `cos queue` as ready while red.
  Now every PR or branch an error's `path` names is left unread for that read and keeps the facts of its last read, and the others of its batch are kept; an error that names none of them leaves the batch unread.
  A batch of 20 that prints no JSON at all (a timeout, a `gh` that could not start, a refused connection), a REST error body (a dead login), a reply whose `data` is `null` or a rate limit is no longer read again one PR per call: over a read's 3 tries it costs 3 `gh` calls, where it cost 63.
  One PR per call stays for a query GitHub refused before it ran (`errors` and no `data` member, as for a PR number that is no `Int`), which costs 21 calls a try as before; a reply with `data: null` cost 1 call before and still does.
  `prstate.gh` raises `Failed` when asked (`check=True`): `gh timed out after <n> s`, `gh could not start: <error>`, or `gh exited <status>: <the last line of its stderr>`.
  A read that read some of its keys is no longer tried again and thrown away because no PR among them was read: it is tried again only when it holds a PR and read no key at all, so a Poller whose one PR GitHub cannot find still promotes its pushed branches.
  Each owner's `Poller` keeps `unread`, {key: {since, at, why}} for each PR and branch its last read left unread, cleared by a read that leaves none.
  `cos doctor` and `cos doctor --alert` count a PR or pushed branch left unread for two of the Poller's reads (2 × `COS_POLL_S`) as late, one never read included, which no last read showed before, whether a task names it or not;
  the `poller-lag` problem quotes the newest failed read with its key, age and cause, escaped, and says to fix that cause instead of restarting the Poller when a read failed in the last two polls.
  A PR's wake key now holds its failed checks: `/ci:` and 12 hex digits of the SHA-256 of each one's name and URL, after a conflict's base and before the comment tokens.
  A job run again has a new URL, so a run that fails again at the same head is a new key and a new wake, and a read of the same failed run again is not; `FRAGMENT` asks GitHub for nothing new.
  A check whose URL does not change when it runs again (some third-party checks) still wakes once per head, as before.
  A check that fails after the wake for another went out is a new key too, so its lead is woken once more, naming every failure; while checks still run, the settle hold counts a further failure as the same burst, as before.
  On upgrade nothing is sent again: a state keeps the key its last read was stored with for as long as today's key of that stored read equals today's key of the new read,
  so a PR that is `ci-failed` when the orchestrator updates keeps its earlier key,
  and with it its `delivered`,
  `pending`,
  `missed`,
  backoff,
  acks and `cos watchdog` records,
  until its head,
  flags,
  threads,
  comments or failed checks change;
  from then on its keys take the new form.
  One case differs from the earlier build: such a PR whose state changes and then returns (a thread opened and resolved at the same head while the same run stays failed) is woken once for the returned state, whose key is new.
  `PR.ack` rows written under either form answer their comments.
  A `Poller.tick` in flight across an upgrade that did not drain replays its journaled read in the earlier shape, which the tick still takes; no handler changed its name or argument, and no stored subscriber entry changed.
- cos files nothing for a prompt you type to a chief: the chief files a request for each promise and for each ask it does not finish in its turn, and `cos chief` no longer registers its `UserPromptSubmit` hook.
  A request's `when` refuses a PR URL and a `<ledger>/<task>` term, with a line naming the term to use (the PR's task); a held request whose stored `when` holds one stays held, and `cos promises` prints that line for it each pass.
  `cos watchdog` files no orphan item for a PR that is only ready to merge, since `cos queue` holds it; a flagged PR still files one.
  A running chief keeps the terms it launched with,
  which say cos files each prompt: after updating,
  run `/compact` or `cos restart-me` in a Claude Code chief whose `SessionStart` runs `cos terms --hook`,
  relaunch an older Claude Code chief with `cos chief` on its ledger,
  and keep a Codex or agy chief running and tell it the new rule: cos files none of your prompts,
  so file each ask you do not finish in your turn with `ledger request`.
- `make test` no longer hangs: `scripts/test.py` gives each unit 900 s (`--timeout <seconds>`), then kills the unit's process group, frees its slot and fails it as `timed out after 900 s` with the output it had printed.
  Each unit runs in a process group of its own, which is killed when the unit ends, when the run is interrupted and when the runner dies, so a unit leaves no process of its group behind.
  An interrupted run names the units that were running and prints their output so far (`INTERRUPTED`), and a filter that keeps no unit is an error (exit 2, `no unit matches <filter>`) even beside one that keeps some, so `make test UNITS="claim.sh typo"` fails.
  Four tests whose stub of `python3`, `jq`, `sed` or `git` ran the path `command -v` found no longer loop forever under a shim that searches PATH again (Corgea's `python3`, which hung `tests/cos-start-recover.sh`): each stub runs the tool after its own directory.
  CI runs `make test` on Linux for every pull request (when it opens or reopens, on each push, and when a draft is marked ready) and cancels the run of an earlier head.
  Its job and the release's may run 30 minutes, up from 20, so the runner names a hung unit before the job is cut.
  The `ci` label starts nothing now, and the docs no longer say the repo is private.
- The merge guard refuses a merge or deploy however its own words are quoted: `gh pr 'merge'`, `gh pr mer\ge`, `gh 'pr' merge`, `gh api -X 'PUT' .../pulls/7/merge` and `python3 'scripts/deploy_web'.py` ran before, because the rules read the raw text;
  they now read it again without the quoting of each word of one piece.
  It refuses four more merges: an `enablePullRequestAutoMerge` or `enqueuePullRequest` mutation, a `gh api` call of `repos/<owner>/<repo>/merges`, and a PUT to `pulls/<n>/merge` whose number is a variable.
  It refuses a deploy script a command's words run, past its `NAME=value` assignments and the wrappers it knows (`AWS_PROFILE=prod python3 deploy_web.py`, `nohup python3 deploy_web.py`, `sudo -u root python3 deploy_web.py`), which ran before.
  A command that names nothing costs time linear in its length: 100 KB takes 0.2 s where 24 KB of quotes took 7.5 s (python 3.9.6), since the deploy rule finds a script's name first and looks for its command's start in the 300 characters before it, where a start further back counted before.
  The README and the chief's terms now say the guard is a filter over one shell command's text that stops a mistake, not a boundary, and that it reads no script file, MCP tool or Code Mode REPL.
  The README also names what else it does not see: a variable or alias, an escape in `$'...'`, a REST call `curl` makes, a push to the default branch, a workflow run.
- `cos evidence` runs in Python now,
  as `verify.judge` in `cos/bin/verify.py`,
  with the same lines and exit codes,
  but that it escapes each character left in its output that a terminal cannot show,
  accepts a regular evidence file of at most 1 MiB,
  and fails on a `git log` failure unless each of git's messages names an absent commit or repo.
  `cos queue` stalls a ready PR of a task with a `check` or a brief on that one verdict,
  `not verified at <sha7>: <first problem>`,
  in place of its own `not verified` and `rules not checked` reasons,
  and as `its task changed while it was read` when,
  between its two reads,
  the task's stored `pr` changed,
  the task ended,
  or its fields changed while either read gives it a `check` or brief.
  A later head keeps an earlier head's review while the PR's own diff has the same patch id (`git patch-id --verbatim`, from the one merge-base of the PR's base commit and each head).
  So a base merge that changes a line within 3 lines of a PR hunk now voids the review, where `covers.py` kept it: the lead asks for one review of the fix delta.
  `cos verify` no longer audits units or counts skipped tests, and `cos queue` no longer shows `removed in diff` or `tests skipped`; a record an older cos wrote still reads.
  Gone: `cos/bin/covers.py`, `briefcheck.py`'s command line, `change.py key`, `cos audit --agent-after` and `verify.py --judge`.
- `cos board` and `cos board --live` without `LEDGER_DIR` read the one ledger whose chief works in the repo of the folder they run in, so a plain shell in that repo shows its chief's board.
  With none or several, and for `--delta` without `--all`, which writes its cursor, they exit 2 with the cause, naming the ledgers under the state root and `--all`.
- A global codex or agy teammate asked from outside a git work tree is told after its role that cos gave it no copy of the asker's directory and that what it reads is its folder and memory,
  and `cos teammate ask` tells the asker on stderr to commit the files in a git repo and ask from there,
  or put their text in the question.
  When agy, asked so, ends with no answer because headless mode denied a file read, `cos teammate ask` says `agy was denied a file read and gave no answer` instead of a cut copy of agy's message.
- `AGENTS.md` states cos's threat model: the normal run it is built for, the failures in scope with each Guidelines entry and the failure it guards, and what is out of scope.
  The `reviewer` teammate reads a repo's threat model and treats a finding outside it as no defect, which it may note in one line.
- The lead terms (`cos/agents/lead.md`) shrank from 4,361 to about 1,480 words.
  A rule that a gate, a refusal or the WAKE packet already carries left the terms, since its refusal or packet names the next step and `cos help <command>` gives each format.
  New rules: review runs in rounds, one full-diff review and then fix-delta rounds on one teammate thread, and stops without asking anyone once no finding is a regression against main ("no worse than main");
  the lead resumes its review or verify subagent on each fix delta rather than starting a new one;
  and the Never list forbids killing a process by name or pattern (`pkill`, `killall`, `kill -1`) or finding one by a `pgrep -f` lookup, so a lead finds, waits on or stops only its own, by the pid, task id or process group it started.
- `cos ack` answers the PR comments and review bodies its wake named, at that head: they no longer set `pr-comments`, so a PR flagged by them alone (a bot's review with no findings, say) reads ready once its other gates pass, reaches `cos queue` and leaves `cos doctor`'s stuck bound.
  A later comment, a new head and every other flag still count, and a wake with other flags beside them comes once more with those alone, unless the PR still keeps a delivery of that state's wake.
  `cos board --live` and `cos pr` derive with the `PR` object's acks and no-checks wait as the object does; `cos pr` reads the object through `PR.get`, says so on stderr when Restate is down, and shows `comments acked: <reason>`.
  A derived state keeps `comments` as GitHub's fact and adds `acked`, the comments an ack answered with its reason.
- `cos close` and `cos check` are Python scripts, `cos/bin/close.py` and `cos/bin/check.py`, in place of the Bash `cos-close` and `cos-check`, with the same output, exit statuses and files when run as `cos close` and `cos check`, but for these.
  A refusal that an `OSError` causes in `cos check`,
  and a result line `cos check` or `cos close` cannot write,
  name the error as Python spells it,
  where the Bash printed the failing tool's message,
  and the log of a check a signal killed names `cos-check: line 1:` in its `Terminated` line,
  where the Bash named its own path.
  A `TMPDIR` it cannot write in no longer stops `cos close`, since it reads the PR's diagnostics in memory.
  With no `bash` on PATH, `cos check` logs the error and exits 127, where the Bash script could not start.
  Run straight from its file, not through `cos`, `cos check` keeps its status when its stdout's reader is gone, where the Bash died of SIGPIPE, and the commands each starts ignore SIGPIPE and SIGXFSZ, as they do under `cos`.
  `cos doctor` warns about a process that runs a `close.py` or `check.py` from outside the install, as it does for its other Python scripts, and still about a `cos-close` or `cos-check` an old install left beside the `cos` command.
- `cos <command> -h` and `cos <command> --help`, the flag alone, print `cos help <command>` and run nothing, for every command `cos help` lists but `cos ledger`, whose own parser answers; `cos close --help` no longer reports `no such task` and `cos tell --help` no longer sends `--help` to the chief.
  `cos help` fits 80 columns: each row holds the command, its access tag and its summary, wrapped under itself, and `cos help <command>` prints the arguments.
- A codex or agy teammate's snapshot no longer stops with `UnicodeDecodeError` on a repo whose HEAD tracks a file name that is not UTF-8: `cos/teammate.py` and `cos/bin/verify.py` read the lists of paths they use from git as bytes, with `-z` where git has it (`count-objects` has none).
  On APFS, which cannot check such a name out, the snapshot's clone now fails with git's own error instead.
  A codex teammate's fence denies each object store a repo borrows whole under `core.quotePath=false` too: before, a store whose name held U+2028 was cut short, and one whose name held a quote and an accent stopped the run.
  `cos verify` refuses a worktree with a staged or changed name that is not UTF-8 under `core.quotePath=false` as dirty; before, it stopped with `UnicodeDecodeError`.
- A `cos tell` or `cos flag` whose ring reached no chief is rung again: both now file their item with `ledger ask --ring`,
  its ring `pending` until one reaches the ledger's chief (`ledger rung`, which only `cos` may run, records it `rung`),
  and each pass of `cos serve`'s `cos watchdog --auto` rings the chief with each open item whose ring is pending,
  once a chief is reachable.
  Each ring, theirs and the watchdog's, holds the ledger's `deliver.lock` from its read of the item to its `ledger rung`, so two rings at once send it once and an item answered before that read is never rung; the watchdog never waits for that lock.
  A ring whose send went out but whose `ledger rung` failed stays pending, so the next pass sends it again.
  Their line for a chief not reached now reads `no live chief reached, so the next cos watchdog --auto pass that reads this ledger rings its chief`,
  where it used to say the item waits for the chief's next start,
  and `Reason failed` replaces `no live chief reached` when Reason could not be read or its send failed.
  `cos doctor` lists each item whose ring is pending, as `<ledger>: inbox #<n> not rung yet (filed <age> ago)`, and a ledger whose inbox it cannot read as `<ledger>: ledger inbox failed: <cause>`.
  The retry does not reach a Claude Code chief idle after `/clear`: Reason Network 0.12.17 keys a session to the conversation it saw at its last Reason tool call, so the chief's new conversation has no address, and its rings stay pending, until the chief makes such a call or restarts;
  cos never rings the conversation before the `/clear`, which may run elsewhere.
  A `cos tell` or `cos flag` item filed before this build has no ring and is never rung again, and `cos promises`'s FIRED items and `cos handoff`'s requests still ring once.

## 0.20.0

- `AGENTS.md` states its last two rules without the PR numbers that introduced them.
  Its guidelines intro drops the capitalised ALWAYS and tells a reader to apply each entry's rule, not copy the form's shape, names or length.
- A claude teammate's `PROFILE.md` can name the Claude Code account its runs use, `account: <name>|default`, so the choice no longer rides the asker's or `cos serve`'s `CLAUDE_CONFIG_DIR`, which `cos serve`'s launchd job does not keep across `cos update`.
  `<name>` is the `~/.claude-<name>` that holds `.claude.json` on the machine that answers, as typed, and `default` runs with no `CLAUDE_CONFIG_DIR`.
  A name that is not `[a-z0-9][a-z0-9_-]*` (a blank `account:` included), or any name on a codex or agy teammate, is refused wherever the profile is read, and one the machine lacks before its harness starts, each refusal naming the profile, the value and that machine's accounts.
  `cos teammates` shows `account: <name>` for a teammate that names one, and `--json` gives each entry an `account` field.
  Its threads' transcripts then stay in that account's config dir on the machine that answers, so a `--thread` there resumes from any asker within a day; a thread begun on another account answers fresh, under a new id.
- `cos start` holds a new lead while `COS_LEADS_MAX` tasks with a lead (5 by default) are open in its ledger, as `ledger board --json` counts them in `leads`, beside its holds on `COS_QUEUE_MAX` and `COS_LOAD_MAX`.
  It refuses before any change, `--dry-run` too, names the open leads and ends with the promise to file, `ledger request --promise --when 'leads<N' -- 'held: <the rerun line>'`, which `cos promises` judges on the same count.
  A rerun of a start that failed half way leaves its own task out of the count and counts it in N, `--recover` is never held, a count that cannot be read only warns, and the rerun line keeps a `COS_LEADS_MAX` set for that start.
- `cos decide watch:ready:<o/r#n>` no longer merges a PR an open ledger task holds: it reads every ledger for the PRs their open tasks hold, so that PR is decided only through its ledger item, behind the verify and rules gates.
  It refuses a `watch:ready:` id while a ledger cannot be read, naming that ledger.
- `cos teammate ask` answers when the profile a teammate last answered from and the one it finds now are one file under two spellings, such as after `~/.config/cos/teammates` becomes a link into a repo, and re-points `profile.json` to the found path instead of refusing with `rename one of them`.
  A global teammate reached through another case of its path, on a disk that ignores case, is global in `cos teammates` and in what its answers read, not scoped to a folder.
  Two asks of one name check and write `profile.json` one at a time, under a flock on the name's state folder.
- teammate: a codex or agy teammate is refused before its harness starts when its folder or its run's copy of `memory/` holds a `.git` in any case (a checkout's dir, or a linked worktree's or submodule's file),
  whose config can hold a token and whose objects hold every older commit,
  or a dir the scan cannot list,
  which could hide one.
- The install links each skill it ships (`teammates`, `handoff`) into `~/.agents/skills/<name>` too, the user-global skills dir Codex and agy read, under the rules it applies to a Claude Code config: a link into a cos install or a dangling one is renewed, your own directory or link is left alone.
  `cos update` runs the installer of the version it replaces, so the update that brings this change links nothing there: run `cos update` again, which links them on an up-to-date run.
  Once `~/.agents/skills/teammates/SKILL.md` is there, remove a copy you linked into `~/.codex/skills/` by hand, as the README said to, since Codex may list the skill twice.
  The lead terms no longer read as a closed list of three teammates: `cos teammates` is the list of who a lead can ask and what each answers, and the three packaged roles stay named for the rules that use them.
  The chief's terms tell it to ask a teammate before it guesses a fact outside its access, and when a listed one fits a design that is still open, and that `--thread <id>` continues an answer within a day.
  A Claude Code chief or lead takes the new terms at its next restart or compaction (README's Terms reload); a Codex lead, and a session launched before that hook, keeps the terms it started with.
  `cos teammates` ends its list with how to ask a teammate, follow up on its answer with `--thread <id>` and correct it with `lesson:`, so one line that names the command is enough for a session on any harness; `--all` and `--json` print the list only.
- `tests/live_autonomy.py` gains five live scenarios that show whether a session under the terms cos renders over-applies them: a lead that keeps fixing review findings past its bar, or a chief that works around a block only the human may clear.
  Each case (`review-stops`, `chief-blocked`) has a control where the opposite action is right (`review-fixes`, `chief-answers`), and `review-unbounded` is `review-stops` with no bar in the brief.
  Run them by hand before the chief or a lead moves to another model, and after a change to `cos/agents/cos.md` or `cos/agents/lead.md`; `COS_LIVE_MODEL` names the model, haiku when unset.
  The isolation probe judges `claude -p`'s SessionEnd by the reason it records, `other`, on which `cos claim-hook` hands nothing on.
- `README.md` says what main does: wrong paths, flags, outputs and refusals are corrected across every section, text about removed features and history is cut, and missing commands, flags, env vars, launchd jobs, state files and merged features are described.
- `cos handoff <brief>` hands a brief that a session outside any lead wrote to its repo's chief, as one request on the repo's ledger keyed by the brief's name.
  The request names the brief, its evidence, the sender and the overlap lines; a new one rings the live chief, or waits on the board for the chief's next start.
  A second run finds the request and rings no one.
  `cos handoff --where <name>` prints where to write the brief and its evidence, under the ledger's `briefs/`, and the brief's template; it refuses a name whose brief exists, so no thread writes over another's.
  Before any write it refuses (exit 2) a brief out of the spec's shape, a brief not named `*.md`, a brief or evidence path outside the ledger's `briefs/`, a brief whose evidence holds no folder, a repo several ledgers share and a folder git cannot read.
  A repo with no ledger on this machine exits 3, so the thread builds the change itself.
  `cos handoff` finds a ledger whose chief `cos chief` registered before its first write; `cos flag` and `cos overlap` resolve a repo as before.
  An open task that shares a path with the brief prints its overlap line, which goes into the request and never refuses.
  The install links every skill cos ships, the `handoff` skill among them, into each Claude Code config cos launches from (`~/.claude`, `$CLAUDE_CONFIG_DIR`, `$COS_LEAD_CONFIG` and each `~/.claude-<account>`), where it linked only `teammates`.
- The README opens with a diagram of how work reaches a merge (`docs/system.png`): you, the chief, its leads, the board, the ledger, the asker, the Poller, Restate's `PR` and `Owner` objects and GitHub.
- A change's state has one derivation, `prstate.derive(facts, prior, now)`, on the facts `prstate.github_facts` reads from GitHub.
  `PR.observe` derives from the facts the poller sends it, and those `cos decide` sends right after a merge, and `cos/bin/change.py`'s `read` derives for `cos pr`, `cos board --live`, `cos evidence`, `cos close`, `cos start --recover` and the resume checks.
  `PR.observe` takes `{facts, cycle}` and fails an earlier build's `{s, cycle}` terminally, so after installing this release on each machine, run `cos install-launchd --refresh` there for `cos serve` (it drains Restate first) and restart every `cos queue --serve` running there.
  A merge made from a `cos queue --serve` page that was not restarted still happens,
  but the read it sends right after is refused: Restate records that `PR.observe` as a failed invocation that writes nothing,
  and the PR's end notice waits for the Poller's next successful read of that PR,
  with no deadline.
  `PR.observe` derives from the facts alone, so a derived field an envelope carries (`no_checks_since`, `ready`) seeds nothing, and refuses facts with an empty head, leaving its stored state as it was.
  A head's no-checks wait stays in the PR object's `no_checks` key, as before; `cos board --live` reads that key beside `last`, so it derives each PR as `PR.observe` does, and a PR reopened at the head its wait began on resumes that wait on the board too.
  `cos board --live` shows a PR's merged `last` over a later read that is not merged, as `PR.observe` keeps it, no longer that read.
  A change's key has one parser, `cos/bin/keys.py`'s `change_key` and `change_ref`, which also takes a change's compare key, `https://github.com/<owner>/<repo>/compare/<base>...<branch>#<ledger>/<task>`;
  the ledger and `when.py` load it by its path, so a malformed `COS_NO_CHECKS_S`, `COS_SETTLE_MAX_MIN` or `COS_POLL_S` stops no `ledger` verb.
  `ledger set pr=` and `ledger decide --pr` take a compare key besides a PR URL exactly as GitHub writes one, each stored as given; as before, a PR URL may spell owner and repo in capitals, and they refuse any other spelling of it, an owner with a dot, PR 0 and a number over 10 digits; a compare key is taken in its canonical form alone, owner and repo lowercase.
  `cos evidence` matches the evidence's `pr` to the task's PR or GitHub's URL by key, so another spelling of the task's PR passes; `python3 cos/bin/change.py key <url>` prints a URL's key.
  `cos pr <url>` takes the task that recorded the URL as given, else the one task whose PR has its key.
  `cos pr`, `cos watch`, `cos unwatch` and `cos ack` read a target whole: one with a scheme as given, one that starts with `github.com/` or `www.github.com/` with `https://` before it, and no other;
  so a compare key is no PR, even when its branch spells a PR's URL, nor is a URL the parser refuses (`.../pull/2/../3`, `http://`, `ftp://`, a compare URL with no fragment, `www.github.com/...`), and no PR URL is found inside other text any more (`see https://github.com/o/r/pull/3` names no PR).
  Readers refuse a URL holding a backslash, which a browser reads as `/`, and a compare key whose base or branch is `HEAD` or has a `/`-separated part starting with `-`.
  Of the PRs GitHub's listing of a pushed branch returns, the poller takes only one open at a head, past one that is not.
  A resume check that lists a PR of the lead's repository and branch with no head, or with a state other than open, merged or closed whatever its head, reads the lead's PR as unknown, so the lead is not resumed.
  A `when` PR term is kept as its key, a PR URL holding a backslash is refused as such, and `cos watches` labels show owner and repo in lowercase.
  A task PR that is no PR URL (an old ledger's bare number) reads as unread: `cos evidence` and `cos close` refuse it.
  `cos close`, `cos evidence` and `cos start --recover` give `change.py read`'s reason when a PR cannot be read (`change: no read of <PR>`, `change: <key> is a compare key; nothing reads one yet`, `change: <value> is no change key`), no longer gh's own error.
- A root `CLAUDE.md` imports `AGENTS.md`, so every Claude Code session started in the cos repo, a lead's subagents included, now loads it.
  A session already running keeps the instructions it started with.
  `AGENTS.md` ends with a `## Guidelines` section: nine entries, one per class of defect the reviewer keeps finding, each with an id, a bad and a good form from this repo and a check.
  `cos/agents/teammates/reviewer.md` asks the reviewer to name the entry's id beside a defect that breaks one, and `no guideline` for a known class no entry covers.
  A live reviewer reads its own `PROFILE.md`, which this change does not touch: copy that sentence into the `PROFILE.md` of each `reviewer*` teammate `cos teammates` lists.
- When a lead's PR merges or closes, cos closes the lead as soon as its turn is over, where it used to wait 15 minutes after the end notice.
  Right after the notice, the lead's machine reads the lead's pane as `cos board` does: idle, waiting on a prompt or errored, or a lead that was gone at its notice and still is, closes at once.
  Any other pane (working, hung, a state `cos board` does not know, or one that cannot be read), or a lead in no worker pane, in more than one, or whose recorded pane is not its worker's, answers `busy`, and the orchestrator asks again every 60 seconds;
  15 minutes (`COS_ACK_MIN`) after the notice the close runs whatever the pane reads, as before.
  A `busy` answer uses up none of a close's three tries.
  A machine still on the previous release refuses the early request (`close_idle`) as a bad request, so its leads close 15 minutes after the notice, as before, until it runs this build.
  A merge you approve in `cos queue`, `cos decide` or the asker is read at once, so its end notice and the close need not wait up to 5½ minutes for the poller's next read.
  That read comes on every exit after a successful merge, after the decision is recorded (or its record failed) and any delivery of its reason to the lead was attempted; when that read or Restate fails, the merge stands and the poller reads the PR as before.
  `cos close` still refuses a dirty worktree and files an item for the chief.
- A brief's `## Scope` now holds a line that starts `files:`, outside a fenced block, listing each repo-relative file or directory the lead changes, with no glob or placeholder.
  `cos start` refuses a brief without one before any change, `--dry-run` included, with the template that shows it; `cos start --recover` still relaunches a task whose brief has none.
  `cos start` then refuses a lead while an open task of the same repo on its ledger shares a path with those files, as declared in that task's brief, committed on its branch or changed in its worktree, printing one line per task with the shared paths and their sources;
  a git read of the repo or such a task's work that fails refuses too.
  The chief answers each task with `--after <task>`, which records `after=<task>` as `ledger set` does, or `--beside <task>`, which records `beside=` on the new task; a rerun's newest answer replaces the old, and only the new task's answers count.
  A name that is no open task sharing a path is refused, and so is an `after=` that leads back to the lead through the open tasks' `after=` fields, since none of those PRs could merge first.
  A worktree on a branch no task of the repo names prints as `other:` and needs no answer; one git cannot read, and an open task whose repo is a folder git cannot read, print a warning and never refuse.
  `cos overlap --brief <file>` or `cos overlap <path>...` prints the same lines from any session, finding the ledger from the repo as `cos flag` does, exits 1 when it prints one and writes nothing.
  The chief's Overlap rule names the command and the two answers in place of comparing files by reading, and its Brief rule names the `files:` line.
  A brief started before this release keeps working under `--recover`, but a fresh `cos start` of it needs the `files:` line first.
  The check finds two tasks that edit one file, not two tasks that change one behaviour from different files.
- `cos chief` opens the asker on the chief's own Claude Code account, whatever `asker.json` records, and an asker still running on another account is stopped and reopened there, with one line naming both accounts.
  A question the stopped asker was showing is asked again by the new one.
  The account `cos chief` is started on decides the chief's too: with the last chief's conversation on another account,
  it starts a new chief on the caller's account and prints the line that resumes the old one there,
  where it used to resume it on the old account and drop the caller's `CLAUDE_CONFIG_DIR`.
  A reopen line for a chief on the default account now unsets `CLAUDE_CONFIG_DIR` (`env -u CLAUDE_CONFIG_DIR`), so it resumes there from a shell on another account.
  To reopen a dead asker by hand, use `chief.json`'s `config`, not `asker.json`'s.
- Channel posts reach a session's start as unchecked notes that never override its brief or chief, and `ledger post` refuses control characters, the bidirectional marks U+200E and U+200F, embeddings and overrides U+202A to U+202E, isolates U+2066 to U+2069, and non-UTF-8 text.
  `ledger channel` and the hook show such characters in an older post escaped, and a filter that matches nothing says so.
- A ready PR whose task has a brief now reaches the human's merge question only once the brief check's file at its head, `<worktree>/.cos/brief-check/<head>.md`, reads with no problem.
  Until then `cos queue` lists it as stalled, `rules not checked at <sha7>: <problem>: <line>`, beside the `cos verify` gate, and one stalled item joins both reasons with `; ` when both fail.
  That row is cut at 200 characters, in `cos queue --json` too, so it can lose the second reason.
  A task with no brief is held to no brief check, as before.
  A Rules line may end `| UNASKED, deletes data` for an UNASKED rule that deletes or overwrites stored data, and the merge question names those rules first.
  A file without marks reads as before.
  A merge answered on a ready PR's question that is no longer the one its item asks now (its text changed at the same head: a brief check rewritten so the rules it shows, the first 3 in order and the count, differ, or its title or notes changed) is refused,
  nothing recorded,
  and the question asked again;
  a send-back keeps the human's words.
  The merge question no longer says `No brief check names this head's rules.` or `Its brief check is incomplete, so there may be more.`, since such a PR is stalled, not asked.
  `cos evidence` drops the old-terms exemption.
  A task with a brief is held to the file and the evidence's `rules` whatever its terms file says, and a task with no brief prints `unverified: rules: <task> has no brief` and does not fail.
  Its rules problems name the file relative to the worktree (`rules: .cos/brief-check/<head>.md is missing`), and a worktree that is gone prints `rules: worktree <worktree> is gone` when the evidence file is kept outside it (else `no evidence file` comes first).
  A `worktree` that holds a NUL byte is not supported: `cos evidence` reads it in Bash, which drops the byte, where `cos queue` reports it as bad.
  `briefcheck.py` takes `<brief> <worktree> <head>` in place of `<file> <head>`, the first two as the task's JSON values, prints `unheld` for a task with no brief, and gives an `unasked` event the mark as a fourth field.
  Its `head` event is now a `problem`.
  The brief check's prompt (`cos/agents/lead.md` step 3) asks for the `deletes data` mark, and limits an `asked by` line to the cases its quoted line names, a rule that goes further split with the rest UNASKED.

  At the deploy, every ready PR of a lead whose task has a brief, and whose head has no brief-check file or one with a problem, drops to stalled, `rules not checked at <sha7>: ...`.
  For each, the chief tells its lead to restart with `cos restart-me`, so `cos terms --hook` loads the new terms.
  A Codex lead, or one launched before the hook, gets the current step-3 prompt pasted instead.
  The lead then runs the brief check at its head, carries each UNASKED id into the evidence's `rules`, updates the PR body, and runs `cos evidence`.
  No push is needed, since the file lives in the worktree.
  A ready PR whose brief check reads clean but was written before the `deletes data` mark stays ready, with its UNASKED rules in file order, so a rule that deletes data may sit past the first 3: have its lead rerun the brief check under the new terms too.
  A lead whose worktree is gone shows `worktree <worktree> is gone`.
  The chief recreates the worktree at the task's `worktree` path from its branch (`wt-impl <branch>`), checks that its HEAD is the PR head, then revives the lead; or the human merges the stalled PR on GitHub.
- A ready PR's row on `cos queue --serve` shows its lead's captures: a thumbnail per still and a play control for the clip, served from the lead's worktree behind the page's token and Host checks.
  A lead lists them in its evidence file as `captures: [{path, kind, sha}]` under `.cos/captures/`, and `cos queue --json` gives a ready item `media`, the entries at its PR head with absolute paths (at most 4 stills and 1 clip).
  The page serves only a path its last item list named, a regular file under a worktree's `.cos/captures/`.
- `cos restart-me --fresh "<handoff>"` lets a chief leave a long conversation at a milestone: the restart pass exits it and runs `cos chief --fresh` in its pane, with its own flags, Claude config and directory, so its next conversation starts small.
  The new conversation's first prompt names the old conversation, its transcript (to search with grep for an id, never to read whole) and the handoff.
  It is refused, with exit 2 and nothing written, with no handoff, in a session whose `COS_ROLE` is not `chief`, and on Codex or agy; it skips the "nothing a restart reloads has changed" refusal.
  The pass counts it done only once the pane's Claude Code runs the new conversation `chief.json` records; anything else after `/exit` pops you up with the line to run by hand, which carries `--fresh` and the handoff.
  While another live process holds the chief's ledger, which `cos chief --fresh` refuses, the pass types nothing, leaves the chief running and pops you up naming that process.
  The request file gains one key, `"fresh": true`: a restart pass from an earlier cos ignores it and resumes the old conversation with the handoff as a plain note, so update `cos serve` on the chief's machine before a chief uses `--fresh`.
  `cos/agents/cos.md` tells the chief to use it after a release or a merged batch; plain `cos restart-me` stays the way to load new code, hooks or terms.
- `cos start` launches a lead only from a brief that is a spec: `## Goal`, `## Done criteria` (list items, each with `proof:`), `## Open choices` (`(none)` alone, or items each with `default:` and `decides:` and one of `lead`, `chief`, `human`) and `## Scope`.
  It refuses any other brief before any change, `--dry-run` included, with a line per problem and the template; `cos start --recover` still relaunches a task whose brief predates the rule.
  The chief's Brief rule names the four headings, and a lead builds an open choice on its default, raising one the brief leaves to the chief or the human only when that default is costly to undo.
- When a lead's PR merges or closes, its end notice goes as `reason-network send --fyi`, which starts no model turn, and the lead sends the chief nothing: `cos/agents/lead.md` no longer asks for `DONE: PR <url> merged` (or `closed`).
  The human's approve of a ready PR in `cos queue`, `cos decide` or the asker merges it and tells no one when it gives no reason, so no `cos decide` line wakes the lead either; one with a reason still tells the lead.
  When cos closes the lead, the host files one open item for the task's driver in that task's ledger, on no task so it outlives the task and with no ring, naming the lead, the PR, merged or closed (`cos close`'s own line) and that cos closed it;
  the chief learns the PR ended from that item at its next wake.
  The item is keyed `auto-close:<task>:<end>`, so a repeated close request files it once; a refused close keeps its one item and adds none, and a `cos close` the chief runs by hand files none, nor does the host's own when it finds the task already ended.
  The `Owner` puts `fyi: <the PR>` on each end notice's deliver request, and the host adds `--fyi` only when the session leads an open task on that PR there, found as its close request finds it;
  a `cos watch` session, every other subscriber and a lead whose ledger the host has not read within 20 seconds of the request still get a waking send.
  Auto-close still runs: an FYI that Reason accepted is a delivered notice, so `cos close` runs 15 minutes later as before.
  A lead that is mid-turn when its PR ends keeps working until that close, and `cos close` still refuses a dirty worktree and files an item for the chief.
  A host from the previous release ignores `fyi` and sends every end notice as a waking message, as before.
- Add a per-ledger channel for sharing one-line learnings without waking sessions.
- The asker runs with `disableAgentView`, so ← at its prompt and `/background` no longer move it to the background.
  Claude Code 2.1.337 forked it there into a copy under a new conversation, which is not the process `asker.json` records, so `cos claim-hook` refused its every dialog and the asker stopped asking with no word to anyone.
  A tagged question the asker's hook refuses in a session that is not the recorded asker now files one open inbox item for the chief per conversation (`ledger ask --as asker`, keyed `asker-unowned:<conversation>`), rung when new, and its reason ends `told the chief (inbox #<n>)`.
  An asker started before this build keeps its settings until it exits; the next one `cos asker` or `cos chief` starts has `disableAgentView`.
- `cos chief` launches the chief on Fable at high effort (`--model fable --effort high`) instead of Opus at `xhigh`.
  A reopen that names the recorded chief's conversation, by hand too (plain `cos chief` or `cos chief --resume <its id>`), keeps the `--model` and `--effort` `chief.json` recorded, so a chief recorded on `--model opus` stays on it; a `--model` or `--effort` the caller gives still wins.
- `ledger stats` is gone: it is now an unknown verb, which prints the usage and exits 2.
  `ledger update`, which only said to reinstall cos, is gone too and fails the same way.
- Account failover is gone: `cos serve` no longer moves a lead or chief whose Claude account hit its usage cap onto the next account.
  `cos failover` now prints the command list and exits 2, `cos machine --write --auto-failover` is refused as an unknown option, and `COS_AUTO_FAILOVER` is no longer read.
  A capped lead or chief now stays where it is until its account's cap resets; then the chief or you tell it to carry on, or you start the work again on another account with `cos start --account <name>`.
  A `machine.json` that still holds `auto_failover` reads as before, and the next `cos machine --write` drops the key.
  `cos serve` removes the `.sweeps/failover` stamp at start, so `cos doctor` does not report it as a late loop.
  `<state root>/.sessions/failover.json` is no longer read or written, and nothing deletes it.
  Automatic revive is gone: `cos serve` no longer runs `cos revive --auto` each minute, so nothing reopens a dead lead, chief or asker by itself.
  `cos revive --auto` now prints the usage and exits 2, `cos machine --write --auto-revive` and `--auto-chief-revive` are refused as unknown options, `COS_AUTO_REVIVE` is no longer read, and `cos chief` no longer reads `COS_CHIEF_REVIVE`.
  `cos revive [--all] [--dry-run]` by hand works as before, and a PR wake still resumes the gone lead it is for.
  No sweep reopens dead sessions on a timer any more; a PR wake still resumes the gone lead it is for, as before.
  Any other dead lead now stays down until someone runs `LEDGER_DIR=<ledger> cos revive`.
  For a lead killed before it wrote a transcript, run `LEDGER_DIR=<ledger> cos revive --dry-run`, run the `husk: rex --autostart=false block close ...` line it prints for that lead's restored pane, then `LEDGER_DIR=<ledger> cos start --recover <task>` from the chief that owns the task.
  A dead chief stays down until someone runs `LEDGER_DIR=<the dead chief's ledger> cos chief` in a Rex pane (plain `cos chief` in the repo for its default ledger), which resumes its last conversation when run on the account that chief ran on and opens the asker beside it.
  A dead asker beside a live chief stays down until someone runs `cd <chief.json's cwd> && env CLAUDE_CONFIG_DIR=<chief.json's config> COS_STATE=<the chief's state root> LEDGER_DIR=<ledger> cos asker`,
  with `env -u CLAUDE_CONFIG_DIR` when `chief.json`'s `config` is null,
  in a Rex pane beside the chief.
  A `machine.json` that still holds `auto_revive` or `auto_chief_revive` reads as before, and the next `cos machine --write` drops them.
  `cos serve` removes the `.sweeps/revive` stamp at start, so `cos doctor` does not report it as a late loop.
  `<state root>/.sessions/revives.json`, `chief-revives.json`, `asker-revives.json`, their `.lock` files and `revive-all-leads-since` are no longer read or written, and nothing deletes them.
  Before updating a machine, stop its old `cos serve`, so no old failover or revive pass runs into the new build.
  Switching them off in `machine.json` is not enough: an old `cos serve` with `COS_AUTO_FAILOVER=1` or `COS_AUTO_REVIVE=1` in its own environment runs them whatever `machine.json` says.
  With a LaunchAgent, run `launchctl bootout gui/$(id -u)/com.0xjgv.cos`, then update; the update's `cos install-launchd --refresh` loads the job again from its file, since it finds the job file running this cos.
  With LaunchDaemons (no screen login), an admin runs `sudo launchctl bootout system/com.0xjgv.cos`, then you update, then the admin runs the `launchctl bootstrap` line the refresh prints.
  Before updating, check that `pgrep -fl 'failover.py|revive.py --auto'` prints nothing.
  Without that, the update's refresh restarts `cos serve` only after the new build is installed, and a pass that had already started runs on until it ends.
  A chief reopen an old revive pass handed to Rex can still run `cos chief --resume` later, on the new build.
  If the chief came back on that conversation meanwhile, that late `cos chief` joins it as a second process, where the old build refused it.
  To spot one, look for a Rex session named after the ledger's directory (`cos-<repo>`) running `cos chief`, or a `chief.json` that lists two processes in `procs`.
  Type `/exit` in the extra one; the chief keeps running in the other.
  The watchdog's quiet-lead ladder is gone: `cos watchdog --auto` no longer nudges a lead with no PR that went quiet, tells its chief, or pops you up.
  It keeps its PR pass unchanged: it subscribes a PR task's lead whose push went unseen, and files and rings the chief with a PR wake no live session takes.
  `cos watchdog` alone prints only what that pass would do, and `auto_watchdog` and `COS_AUTO_WATCHDOG` switch it as before.
  A quiet lead with no PR now stays quiet until the chief or you look: `cos board` marks a pane with no Rex status update for `COS_HUNG_MIN` minutes hung.
  `<state root>/.sessions/watchdog.json` loads as before: the ladder's keys in an entry (`gen`, `nudged`, `incident`) are no longer read or written, and go when the task ends.
  No upgrade order is needed for the watchdog: an old pass mid-nudge sends at most one more message.
- The chief runs on Claude Code only: `cos chief --harness codex` and `--harness agy` are gone, and with them the doorbell, which only woke an idle agy chief.
  `cos chief --harness` or `--harness=<x>` anywhere before `--`, with any value, `claude` included, prints `cos chief: a chief runs on Claude Code only: --harness is refused` and exits 2, with nothing launched or recorded.
  `cos doorbell` is an unknown command: cos prints its usage and exits 2.
  Leads on Claude Code or Codex, teammates on any harness, `cos claim-hook --harness <kind>` and `cos start --harness` work as before.
  A `chief.json` that a Codex or agy chief wrote (`harness: codex` or `agy`) still reads: `cos chief` never resumes its conversation, refuses while its process runs, looking up its Reason address as that harness's, and names no claude command that would reopen it;
  `cos chief --resume <its conversation>` prints `cos chief: <id> is the <codex|agy> chief's conversation, which claude cannot resume: --resume is refused` and exits 2 with the record as it was, and a new chief on that ledger records no `previous`;
  with no `LEDGER_DIR`, a chief in a repo whose `cos-<repo dir>` such a chief recorded first still takes `cos-<repo dir>.claude`.
  `cos restart-me` in a Codex or agy chief (its `COS_ROLE` is `chief`) prints `cos restart-me: cos cannot restart this <codex|agy> chief: a chief runs on Claude Code only, and no cos command reopens this one; keep running` and exits 2, without telling it to exit;
  in a Codex or agy lead or worker it names `rex-agents resume` as before.
  A Codex or agy chief that runs through the update keeps running, and nothing reopens it.
  An agy chief's doorbell started before the update is its own session: it keeps ringing the chief and appending to `doorbell.log` until that chief exits; this build only starts no new one.
  The folder a past agy chief left, `<ledger>/agy/` (its agent, its plugin and `doorbell.log`), is not read or written by this build, and nothing deletes it.
  A `cos-<repo dir>.agy` or `cos-<repo dir>.codex` ledger stays, read by `cos queue` and `cos board --all` as any ledger is, and only `LEDGER_DIR` opens a chief on it.
- The chief's side pane is gone: `cos chief` no longer opens `cos side <ledger>` beside the chief, since the asker already puts the human's decisions to them, and `cos queue` lists them.
  `cos side` and `cos side --open` are unknown commands: cos prints its usage and exits 2.
  `cos chief --no-side` prints `cos chief: the chief opens no side pane: --no-side is refused` and exits 2, with nothing launched or recorded; a `--no-side` after `--` is claude's, as before.
  In Rex, `cos chief` opens the asker on the chief's right, a third of its tab, where the side pane opened, and no longer below a side pane.
  cos neither closes a side pane an earlier chief opened nor reopens one: close it yourself.
- Merge when verified is gone: the human's standing approval of a ready PR and `cos merge-verified`, which merged it later at a head that only merged its base, are removed, since it never merged a PR, no ledger holds a standing decision and no machine lists a merge repo.
  `cos serve` no longer runs `cos merge-verified --auto` on the orchestrator, and `cos doctor` no longer lists that loop.
  `cos decide --standing`, `ledger decide --standing` and `--base`, `cos evidence --strict`, and `cos machine --write --merge-repos` and `--auto-merge` are refused as unknown options, and `COS_AUTO_MERGE` is no longer read;
  the queue lists no PR as merging when verified or its approval as lapsed, and neither `cos queue --serve` nor the asker offers Merge when verified.
  A ready PR held by its after= field is listed as before, takes no approve, and the asker leaves it out until the PR it waits on has merged.
  `cos/bin/covers.py <H> <H'> [--base <ref>]` keeps the rule by which `cos evidence` takes a reviewer's answer at an earlier head, with the same output and exit codes, and imports only `effects.py` beside the stdlib.
  A ledger that still holds a decision event with `standing` true, or a `standing-lapsed:` note, loads and is decided on as before, and that event decides no head.
  A `machine.json` that still holds `merge_repos` or `auto_merge` reads as before, and the next `cos machine --write` drops the keys.
  `cos serve` removes the `.sweeps/merge-verified` stamp at start, so `cos doctor` does not report the removed loop as late.
  Files a past run left under `<state root>/.verify/` are no longer read or written, and nothing deletes them.
- The canary is gone: `cos serve` on the orchestrator no longer runs the installed `cos check` on the cos repo's main every 15 minutes.
  An orchestrator still on the old version switches the canary off first with `cos machine --write --auto-canary off`,
  then waits until `<state root>/.canary/running` is gone or the process group whose id it starts with has exited,
  then updates: each command a pass runs has its own process group,
  which a `cos serve` restart leaves running,
  and only the next pass held it to the pass's one-hour limit.
  `cos doctor` no longer prints the canary's last pass or its switch, and `cos doctor --alert` no longer files `canary:<sha7>:<verdict>` or `canary:unfetched` items for the cos ledger's chief.
  `cos machine --write --auto-canary` is refused as an unknown option, and `COS_AUTO_CANARY` and `COS_SRC` are no longer read.
  A `machine.json` that still holds `auto_canary` reads as before, and the next `cos machine --write` drops the key.
  `cos serve` removes the `.sweeps/canary` stamp at start, so `cos doctor` does not report the canary as a late loop.
  Files a past run left under `<state root>/.canary/` are no longer read or written, and nothing deletes them.
- The learn loop is gone: `cos retro`, `cos distill`, `cos cost`, `cos improve`, `cos prompt distill` and the suggestion box (`cos flag --idea`, and its triage in each distill run) are removed, with the offline wake-triage experiment (`scripts/wake_triage.py`).
  `cos serve` no longer runs `cos improve decisions` and `cos distill` at the weekend, and `cos doctor` no longer reports a failed or late distill from `.distill-failed` or `.distill-ran`.
  Running `cos retro`, `cos distill`, `cos cost` or `cos improve` prints the command index and exits 2, as any unknown command does; `cos prompt distill` is an invalid prompt name and exits 2.
  `cos flag <ledger|repo> "<issue>"` files defects as before; `--idea` and `--problem` are refused as unknown options.
  Files a past run left under `<state root>/distill/`, `<state root>/improve/` and each ledger's `actions.jsonl` are no longer read or written, and nothing deletes them.
- CI fails when the durable tests would skip: `test.yml` and `release.yml` set `COS_REQUIRE_DURABLE=1`,
  which `scripts/test.py` passes to each unit and `tests/durable_harness.py`'s `skip_reason()` turns into an error,
  so a broken `restate-server` install no longer gives a green run that tested nothing.
  A local `make test` without `restate-server` still skips them.
- `make test`, and so CI and `cos check`, runs ruff 0.17.6 through `uvx` after the reflow check, with pyflakes (`F`) and silent `except: pass` (`S110`) for Python 3.9, so an unused import or a silent `except: pass` fails it; a catch that swallows with `return` or anything but `pass` still passes.
  The tree passes it: unused imports and f-strings are gone, `tests/test_queue.py` loses a second copy of its `merges` helper, and the two remaining silent catches carry a `noqa` with their reason.
- The asker runs on Haiku, and each of its model calls carries only its own prompt (`--system-prompt`), the tools Bash and AskUserQuestion, and cos's hooks.
  It loads no MCP server, no user, project or local settings file, no auto-memory, no advisor tool and not the built-in easel plugin's chart tool.
  Its first call drops from about 33k tokens of start-up context to about 3k (print mode, measured on Claude Code 2.1.337).
- AGENTS.md runs one test through `scripts/test.py`, whose junk environment keeps a lead's real ledger out of it, and says how a probe or live proof run by hand stays off the real ledger and the chief's address.
- `cos start`, and `cos start --recover`, give a lead in a Cargo repo a `target/` of its own in place of `wt-impl`'s link to the root's, so leads no longer run each other's builds; a lead's first build is cold.
- `cos board --delta` is a chief's wake read: it prints the header lines and needs the human in full, then only the rows that are new or changed since this conversation's last `--delta` read, then one line naming the tasks and requests no longer open and one counting those it left out.
  It keeps that conversation's cursor in `<ledger>/board-cursor/<hash>.json`, its one write; a conversation's first read prints the whole board, and plain `cos board` still writes nothing.
  `cos board` now heads the PRs that ended in the last 24 hours `merged or closed in the last 24h:`, not `since last look (24h):`, since the window is fixed.
  A Claude Code chief gets a `PreCompact` hook: `cos claim-hook` prints instructions that keep the compaction summary to ids and the human's corrections and drop briefs, terms and listings, and end with the chief reading plain `cos board` and `ledger inbox`.
  A chief running now gets the hook only after `cos restart-me` (or an exit and `cos chief`).

## 0.19.0

- A behaviour rule a lead invents no longer reaches the human's merge looking like the spec.
  The lead's brief check writes `.cos/brief-check/<head>.md`: each rule the diff adds or changes with the brief or ticket line that asks for it, or `UNASKED`, then every writer of a changed field or state transition, and the inputs to each path that deletes or overwrites data.
  `cos evidence` fails while that file is missing at the PR head,
  names another head,
  lacks a section header,
  is not UTF-8,
  holds a second Rules heading,
  opens with another or follows Rules with one other than Writers,
  holds no Rules line,
  a malformed one (an `asked by` must quote a line) or one id on two,
  and while an UNASKED rule's id is missing from the evidence's new `rules` list (`{id, rule, decision}`, each id once, the decision `asked <item>`, `assumption` or `removed`),
  or marked `removed` while the head's brief check still names it;
  on a pass it prints `rules: <n> asked, <m> unasked` and each unasked rule.
  `cos evidence --strict`, as `cos merge-verified` runs it, holds a gated lead to the same file, so a standing approval lapses at a head without one.
  The asker's merge question for a ready PR adds `Adds N rules the ticket did not ask for: ...`, from the UNASKED rules of the brief check at its head, each cut to 80 characters with `…`;
  when the lead's terms ask for brief checks (the same gate as `cos evidence`) but none names that head, it says that no brief check names this head's rules.
  The lead terms change on every ledger: the brief check's prompt asks for the file, its Rules from the PR's whole diff at every head and each `asked by` quoting the brief, the ticket or a decision of the chief or the human, never the lead's own words;
  the evidence carries `rules`, the PR body lists them and follows each change, and the question to `reviewer` carries the brief's text and asks for unasked rules, writers and deleting paths.
  The packaged `reviewer` role ends an answer to a question that carries a brief or ticket with those three lists; a reviewer teammate made before this release keeps its own `PROFILE.md`, so add the line from `cos/agents/teammates/reviewer.md` to it or make it anew.
  A lead started before this release keeps a terms file without the rules list, so `cos evidence` prints `unverified: rules: <task>'s terms predate the rules list` for it, whatever its evidence's `rules` hold, and does not fail until `cos start --recover` writes its terms anew;
  a restart, or a `cos revive` that resumes the lead's conversation, keeps the old file.
- `cos verify [<task>]` runs a task's `check` on its worktree's HEAD merged onto the tip of origin's default branch, which it fetches as the base, in a clean worktree of the installed cos's own.
  It records the verdict at that HEAD in `<state root>/verify/<sha>.json` (its output in `<sha>.<attempt>.log`, which only that record names, so no rerun writes over it).
  The record names the head (`sha`), the tip (`base`, `default_branch`), `merge_base` and the commit the check ran on (`merged`).
  That commit is the base's tip when it holds the head already,
  the head when the head holds the tip,
  else the head merged into the tip as GitHub merges a PR into its base,
  from `git merge-tree --write-tree <tip> <head>`,
  which reads the tip's `.gitattributes`,
  not the lead's checkout's,
  and `git commit-tree`,
  the tip its first parent,
  with a fixed author and committer dated a second after the newer parent's committer date and no signature;
  a head that passes alone but fails merged onto the tip fails, and one whose merge conflicts fails with no check run (`conflicts with <default>@<sha7>: <paths>`).
  No git command of its own, nor `ledger show`, nor the check, sees the caller's repository-local git variables (git's own list, `git rev-parse --local-env-vars`) or `GIT_NAMESPACE`, replace objects and the lead's sparse checkout are off, and its fetch writes no `FETCH_HEAD`.
  When the base's tip has a `scripts/test.py` that takes `--list` (the new `scripts/test.py --list [--root <dir>]`, which prints each unit's name, runs nothing and writes no bytecode),
  that runner,
  run from the tip's checkout,
  names the units the head must run before the check runs,
  those of the merge-base's tree: a unit with no `ok` line,
  a unit gone while the head's diff from the merge-base leaves its file alone,
  and the tip's does too or the tip still lists it,
  no unit run,
  or a tree the runner cannot list fails the head,
  and a unit whose file the diff changes or deletes passes as removed in diff;
  it lists the merged tree in a checkout of its own, not the check's, and the tip's own tree;
  a runner that predates `--list` (it exits 2 on argparse's `unrecognized arguments: --list`), or none, leaves the exit alone to judge.
  A check that exits non-zero, moves HEAD, changes a tracked file or leaves a checkout whose HEAD or status git cannot read or cannot start on fails it too.
  `cos evidence` reads that record at the PR head in place of `.cos/check/<head>.log` (`verify: <cmd> passed at <sha7> (<record>)`, else `verify: <why>; run cos verify`),
  and so does `cos merge-verified`,
  which waits on no record or a run in progress,
  read by itself or on `cos evidence`'s verify line,
  and lapses on a failed one or one of another command.
  A record passes only while no run at its SHA is in progress,
  read under a shared lock on its marker that no run can take meanwhile (a SHA with no marker, which a run makes before its record, reads `no record`),
  and only when it is a pass throughout (verdict `pass`, exit 0, no why, no unit not run or dropped; an empty why reads `failed`).
  `cos queue` lists a ready PR whose task has a `check` field and no passing record at its head as stalled, `not verified at <sha7>: <why>`, so the chief never asks it;
  a passing record's removed units and the tests it skipped (summed over every runner the check ran), from the read that passed it, end the row's ask and the merge question's title as `(removed in diff: <units>; <n> tests skipped)`.
  The row's ask alone then ends with `verified on <default>@<sha7>`, the record's tip, and `, <n> behind` while the lead worktree's `origin/<default>` is n > 0 commits past it.
  `cos chief` and `cos revive --auto` open the asker's pane with their own state root as `COS_STATE`, so the asker reads the `cos verify` records the chief's queue does.
  `cos check` still writes `.cos/check/<sha>.log` for development and the canary; nothing reads it as evidence.
  The canary reruns a failed unit alone up to 3 times, and `cos doctor` calls it a defect only when all 3 failed; a record from before, with one rerun, is unknown until `rm <state root>/.canary/result.json` reruns the pass.
  This changes the lead terms on every ledger: a lead runs `cos verify` in place of `cos check` before each push.
  Rollout: after the deploy, the chief runs `cos verify <task>` once for each open PR's task, or every ready PR in every ledger drops to stalled at once;
  a PR that forked before `--list` landed is audited by main's runner all the same;
  `cos verify <task>` verifies the lead worktree's HEAD and refuses a dirty worktree, so the chief's run covers a PR whose worktree is clean at its PR head, and for any other the lead runs it.
  Open risks: a head whose runner prints fake `ok` lines passes (the diff shows it);
  the record is a file the lead's own Unix user can write, so a lead that forges one on purpose passes;
  the base is fetched from origin as the lead's repo config names it;
  the base is origin's default branch, so a stacked PR is audited against it;
  a repo with no `origin/HEAD` is audited against origin's `main`, and refused when origin has none;
  a remote whose default branch changed since the clone cached `origin/HEAD` is audited against the old one while it still exists;
  two forks that share a head SHA share its record, so a pass under one's base runner passes the other's PR too, and with different checks each run replaces the other's record;
  a SIGKILLed run leaves its worktrees under `<state root>/verify/work/` and its check's process group running, which a rerun at that SHA does not wait for, and records and their logs are never pruned, a replaced record's log included;
  a base tip whose `scripts/test.py` is not cos's runner and does not refuse `--list` as argparse does lists whatever it prints, or fails to list, so every head fails;
  the base tip's runner names the units for every open head, so a change on main to how it names them fails each head whose own runner still names them the old way until that head merges main;
  a check that leaves a process in the background is judged on the output written by the time the check itself exits, and what that process writes later lands in the log unjudged, so `ok` lines it prints late fail the head;
  a replace ref in the lead's repo reaches a unit that runs git itself, since `scripts/test.py` passes a unit only `PATH`, `LANG`, `LC_ALL` and `TMPDIR`;
  a check that reapplies sparse checkout in the verification worktree narrows it again, since that worktree inherits the lead's `core.sparseCheckout`;
  a check that needs a git config the caller passes in `GIT_CONFIG_COUNT` or `GIT_CONFIG_PARAMETERS` (`git -c`) runs without it;
  the merge onto the tip reads the lead repo's `info/attributes` and global attributes file beside the tip's `.gitattributes`, and runs any merge driver the lead's repo configures;
  a chief and `cos revive --auto` on one machine with different `COS_STATE` roots open the asker on different roots, so an asker the revive reopens reads the records under the revive service's root, not the chief's (both default to the same root);
  a record stays a pass once the tip moves on, so a head verified on an older tip shows only as `n behind`, counted against the lead clone's last fetch of origin;
  and a lead on another machine writes its record there, not where `cos queue` reads it, so its PR stays stalled.
- A check GitHub Actions never started because the account's payments failed or its spending limit is reached now reads `BLOCKED`,
  not failed: it sets no `ci-failed` flag and sends no WAKE,
  `cos queue` treats the PR as one with no checks once its grace passes (ready, or for a task with a `check` field once `cos verify` passes at its head),
  `cos board` and `cos pr` show `CI blocked: billing`,
  and `cos doctor --alert` pops the human up once per GitHub owner (`ci-blocked:<owner>`) where each PR was a stuck-PR item for its chief.
  A real failure beside it still wakes the lead, and a check that runs again gates as before.
  The poller's read asks each check run for its first annotation: the same one GraphQL call per 20 PRs, 3 points per PR instead of 2.
- Asks to one teammate now run at once, up to 4 per machine, where each used to wait out the whole run before it.
  Each run works on its own copy of the teammate's `memory/` in its slot's `runs/<i>/` of its state folder, and when it ends, answered or not, what it changed merges back into `memory/` under `run.lock`, with `git merge-file --union` when another run changed the same note meanwhile.
  A killed `cos teammate ask` leaves its slot to its harness until that ends; the next run to start then empties its dir, the killed run's notes unsaved.
  A claude teammate's own settings can no longer grant it an `Edit` of `memory/` itself.
  The teammate prompts name its memory directory, the copy its run gives it, rather than `memory/`.
  A claude teammate whose `memory/`, or its run's copy, has a glob character (`*?[]\`) in its path refuses the ask with `rename it`, since a permission rule naming that path would match another.
- `cos claim-hook`'s guard still refuses a command whose text names `gh pr merge`, a `gh api` merge or a deploy, but now lets it run when each command in it is inert: `grep`, `rg`, `ledger`, `cat`, `echo`, `git commit`, `git log` and a few more, with no variable assignment or wrapper before it.
  So a commit message, a grep or a ledger note that names a merge is no longer refused, and the refusal lists the inert commands, so an agent can run the one that names it alone.
  It now also refuses `gh pr -R o/r merge` and other `pr` flags before `merge`, a `gh pr merge` split by a line continuation, a `mergePullRequest` mutation in a heredoc, `/usr/bin/python3 deploy_web.py`, a deploy script whose path holds a space, and a deploy inside `sh -c '...'` or after `eval`.

## 0.18.0

- The Stop hook refuses a stop that owes a WAKE again: #218's merge onto main dropped the `owner_hash` import that #236's per-session Stop lock calls, so every Stop hook raised `NameError` and printed nothing.
  `cos claim-hook` still exits 0 when it raises, but now appends the traceback to `.sessions/hook.log`, so a hook that breaks this way leaves a trace.
  A `PreToolUse` or `PostToolUse` for a tool with no command (Codex's hooks match every tool) returns quietly instead of raising `KeyError`.
- A lead's `cos teammate ask` now records its wait in its own ledger while it runs (`$LEDGER_DIR/teammate-waits/<teammate>/`, locked for the ask's life, so a dead ask silences nothing); an ask with no `LEDGER_AS` or `LEDGER_DIR` records nothing.
  For an hour from its start, `cos watchdog` neither nudges that lead nor files its missed wake for the chief, and `cos doctor --alert` files no stuck PR for it, so leads queued behind a teammate's long review no longer raise false alarms.
  `cos board` shows the wait on the lead's row, `waiting on <teammate> since <HH:MM>Z (queue <n>)`, `<n>` the earlier recorded lead asks of that teammate still in flight in the ledgers under the same state root, each counted once, and a lead waiting with a hung pane is no longer under leads stuck.
- `cos start` holds a new lead while this machine's 1-minute load is at or over `COS_LOAD_MAX` (3 by default) a core, as it holds one while `COS_QUEUE_MAX` PRs wait on the human.
  Its refusal names the load and the cap and ends with the promise to file, `ledger request --promise --when 'load<N' -- 'held: <the rerun line>'`, N the cap times the cores, which `cos promises --auto` fires once the load drops below it.
  The rerun line of either hold keeps a `COS_LOAD_MAX` or `COS_QUEUE_MAX` set for that start.
  `--recover` skips the hold, and `--dry-run` reads no load.
- `cos teammate ask` to a codex or agy teammate no longer refuses a repo that tracks its own codex hooks, `.codex/hooks.json` and `.codex/hooks/`, such as a Stop hook.
  The `~/.codex` deny had been applied to repo paths as `.codex/**`, so every such repo was refused.
  A file under `.codex/hooks/` is still refused by its name or path there, and the rest of `.codex/` (`config.toml`, which can hold a bearer token, and `history.jsonl`) stays refused.
  A secret's name now matches in any case, so `AUTH.JSON` or `prod.PEM` is refused as a case-insensitive disk would open it, while an env template is exempt only by its exact name (`.env.example`, not `.env.EXAMPLE`) and never under a refused dir (`.env.d/.env.sample`, `.ssh/.env.example`).
  The deny on your real `~/.codex` is unchanged.
- The `Stop` hook ends within its 5 s budget in all: an ingress or admin request's timeout now bounds the whole request,
  from connect to the reply's last byte,
  not each socket read,
  so a restate-server that answers a part at a time no longer holds the hook past Codex's 10 s hook cap (measured 16.2 s before).
  A wake `Owner.stop` names to a hook that gave up waiting is named again at the next stop: the hook's `stops.jsonl` rows, written once it has printed the reason, are the record of what it named, and it sends their PRs and keys to `Owner.stop` as `{seen}`.
  An earlier build's hook sends no body, and `Owner.stop` marks its wakes as before; a hook of this build against an orchestrator not yet updated gets HTTP 400, logs one `hook.log` line and lets the stop stand, so update the orchestrator first.
  The durable test harness waits until every restate partition answers an admin query, not only for `/health`, which fixes `test_durable_poller.BaseTests` failing with "partition N doesn't exist on this node" on a loaded machine.
- The `Stop` hook sets the `Owner.stop` socket timeout to 5 s minus its elapsed startup time, with a 10 ms minimum, not 1.5 s.
  Under load the hook spent most of 1.5 s starting, gave up, and `Owner.stop` still marked the wake as named, so neither that stop nor the next was refused.
  `test_durable_pr.StopGateTests` failed for the same reason under `make test`.
- A suggestion box: `cos flag <repo> "<idea>" --idea --problem "<what you observed>" --evidence <path>` files an improvement idea for any repo as an item to `ideas` in its ledger, which rings no one, and refuses an idea with neither a problem nor evidence.
  `cos distill` triages the box each run, an empty week and a failed session included: its session gives each idea a cause, recorded as an `idea` row in `outcomes.jsonl`;
  ideas fold by ledger and cause, rank by their sources plus the tasks whose lessons share the cause, and the box asks the human about at most 3 rows a week in `cos queue`, none while it holds `COS_QUEUE_MAX` items.
  Each ask's key names the ideas it covers, as many as fit it and the question `cos queue` shows whole, the new evidence first.
  The human's answer is the decision `cos decide` records,
  which follows each idea by its ledger,
  sender and words through a change of its cause or evidence: a built or dropped row's ideas are told to their senders' ledgers once per decision and answered,
  and a dropped idea filed again asks no one unless it brings a source or evidence path the human was not shown.
  A run asks once about an idea, and an ask whose answer the ledger lost takes no second decision (`ledger decide --answer` refuses an item a decision already names): the triage gives the driver the decision and answers the ask.
  The ranked backlog is `distill/<date>.suggestions.md`, written every run, and `cos distill --dry-run` prints the triage first, filing nothing.
- A session that answers a WAKE with a push after its ack timer (`COS_ACK_MIN`) ran out no longer has that push offer it the WAKE again.
  A push of another head than the missed wake's, from the session it was delivered to, as `cos claim-hook` sends it through the branch, clears `missed` and any offer of that wake to another subscriber.
  A push `Branch.promote` carries does not answer a missed wake: it may predate the wake.
- `cos teammate ask --thread`, `cos teammate tidy` and `cos teammates --report` skip a non-blank `requests.jsonl` line that holds no JSON object in UTF-8, such as a record a killed ask cut short, which `cos evidence` skips too.
  Before, such a line made `--thread` raise, `tidy` exit 1 on every run until the line was removed, and `--report` drop that teammate, or every teammate on a `null` line.
  `--report` counts those lines in a new `skipped` field on the teammate's row, so a damaged log is visible.
- A chief's promise now fires itself: `ledger request --promise --when "<terms>"` (or `ledger set <req> when=`) holds it with its trigger,
  a task or another ledger's task ended,
  a PR merged or closed,
  a UTC time passed,
  `queue<N`,
  `leads<N` or `load<N`,
  and `cos promises --auto`,
  a new `cos serve` loop on every machine,
  files one `FIRED` item for the chief and rings it once every term holds,
  so a chief restart loses nothing.
  A request waiting on its trigger reads `held` under `cos` on `cos board`, and a blocked task's `wait_for` fires the same way once its task ends.
  Each fire is one ledger write, `ledger fire`, which composes the item from the ledger as it writes and files it only while the setting the pass judged still arms the trigger and it is due.
  Setting a request's `when` or a task's `wait_for` again, to the same terms too, arms it again and closes the task's FIRED item still open.
  `cos machine --write --auto-promises off` or `COS_AUTO_PROMISES=0` switches the loop off.
- A task the chief owns itself (`ledger new` with no `--lead`) no longer reads as a dead lead: `cos watchdog` files no "its lead has no live pane" item for its PR and words a missed wake with no lead,
  `cos board` shows `worker=chief` and never `next: resume`,
  `cos revive` skips it as `no lead: the chief owns it`,
  `cos decide` tells the chief,
  not a lead named after the task,
  and `cos watches` and the `cos queue --serve` board show it as the chief's,
  never gone.
  `cos start` and `cos start --recover` on a task that names no lead now set `lead=<lead>`, so the lead they launch is supervised; on a task that names another lead they refuse.
- Every lead is the poteto lead: `cos start` takes no `--profile` and refuses one, naming the change, and `cos profiles` and `cos terms --profile` are gone.
  For a lean, bounded implementation that needs no PR of its own, a chief uses its harness's native subagents (Claude Code's Agent tool); a lead is for work that ends in a PR.
  The tester and humanlayer profiles are deleted, and the lead's terms move to `cos/agents/poteto/` under the heading `## Poteto lead`.
  `--harness` with `--why`, the limits, `--requires`, `--check`, `--code-mode` and `--account` work as before.
  A task no longer records `profile=`, and `cos retro` drops its `profile` column.
  An old task's `profile` field (`tester`, `humanlayer`, `poteto`, `poteto-auto`, `lead`) is ignored: `cos start --recover`, `cos revive` and `cos terms --hook` treat it as the poteto lead with the same settings and terms;
  a `poteto-sol` task that recorded no harness now relaunches on the default `claude:opus:medium`.
  A relaunch of a `poteto-auto` task (`cos start --recover` after its conversation is lost) runs the lead's `bypassPermissions`, not that profile's `permission_mode: auto`; a resume keeps the mode it launched with.
  `cos profile [--harness <spec>]` takes no name and opens the poteto lead.
  `~/.config/cos/profiles/`, the human's `poteto-auto` among them, stays on disk untouched, but cos no longer reads it.
- Your decisions reach you through the asker,
  `cos asker`: a Claude Code session of its own per ledger,
  on Sonnet with Remote Control on (named `<ledger> decisions`),
  that asks each decision waiting on you,
  an ask or a ready PR,
  in Claude Code's question dialog,
  one at a time and with no timeout,
  so it shows on your phone too.
  In Rex, `cos chief` opens it beside the chief, below the side pane, for a chief on any harness, unless the ledger's asker runs (`<ledger>/asker.json`); `cos asker` with `LEDGER_DIR` set starts it anywhere, and a second one is refused while the first runs.
  While the chief runs in a Rex pane, `cos revive --auto` reopens the asker there once it is gone, a pane closed by hand included, with a lead's backoff and its pop-up after three reopens in an hour.
  It loops on `cos asker --wait`, which blocks with no model turn until a decision waits that it has not asked and prints its question; its hooks let through only cos's questions, exactly as given, with no answers the model filled in, and record your answers as `cos decide` would.
  An approve that merges (`cos decide`, `cos queue --next` and `--serve`, `cos side` and the asker) reads the PR's base and head on GitHub right before the merge,
  with the merge method,
  and records nothing when either is not the one cos read,
  or when cos read no base at that head (a `cos watch` PR's base comes from its last read).
  The chief no longer asks you anything: `cos chief` launches Claude Code with `AskUserQuestion` disallowed, so its turn, and every lead waiting on it, never waits on you, and your answer to its own task-less ask reaches it over Reason.
  `cos chief`'s own options to Claude Code (that one, its settings and hooks, its terms) go before a `--` you pass, after which Claude Code reads no option.
  `ledger decide --dialog` now records only from under the process `asker.json` records, not `chief.json`'s, and only while the asker's answer hook records that call; a tagged question in any other session is denied.
  Gone with the chief's dialog: the decisions its prompt hook handed it, the hold while its leads waited on it, the `PermissionRequest` hook 0.16.0 added to close a dialog left unanswered after `COS_ASK_MIN` minutes, and `asks` in `chief.json`.
  Gone too from 0.17.0: the chief's overdue questions (`COS_ASK_AFTER_MIN`), the doorbell beside a Claude Code chief (`COS_BELL_MIN`), `overdue` in `chief.json` and the `closes HH:MM` stamp on a chief's question;
  `cos side` still lists every ledger's waiting decisions and marks one waiting 15 minutes or more.
  The side pane decides whether or not an asker runs, so a dismissed or interrupted asker never leaves you without a way to decide.
  A chief started before this build keeps its old hooks until its next `cos chief`: cos denies the questions it would ask, so its decisions wait for the asker; start one with `cos asker` meanwhile.
  A chief dialog left open across the update records nothing when answered: answer or close open chief dialogs before updating, then restart the chief.
  Stale sessions and Account failover do not move the asker; once it exits, `cos chief` and the reopen start it on the account it ran on, which `asker.json` records (with `CLAUDE_CONFIG_DIR` unset for the default account), whatever the chief's harness or the pane's shell sets.
- You can approve a ready PR once, at the head you saw, to merge when verified: the decision dialog's `Merge when verified` option, `cos decide --standing <id>@<sha>` or `cos queue --serve`'s button.
  cos then merges it by squash, with no further question, at a later head that only merges its base, once `cos check`, `cos evidence` with an independent review, resolved threads and mergeability all pass there again (`cos merge-verified`, run by `cos serve`);
  any other commit or failed check hands the PR back to you in `cos queue` with its reason.
  Only repos on this machine's merge list take one, and the list starts empty: you add a repo with `cos machine --write --merge-repos <owner>/<repo>`, which no agent may widen.
  A Corgea repo, one whose owner or name is `corgea` in any case, is never listed nor merged this way.

## 0.17.0

- `scripts/wake_triage.py` labels each review WAKE (review threads, PR comments or CHANGES_REQUESTED) from the woken session's own Claude Code transcript as change, answer or nothing.
  `rebuild` writes one row per wake to `.cos/wake-triage/wakes.jsonl`: its items with author class and priority, its window's units, and what the session did.
  `score` prints base rates per item class and scores cheap skip rules on wakes they were not designed on: wakes skipped, wrong skips, units saved per week, and what delaying a skipped wake to a later one would save.
  It reads transcripts only and is not part of the installed package.
- `cos queue --next` now records the option the human picked when two options of an ask share an id.
- A conflicting PR's lead now gets a new WAKE when a poll finds the base branch at a new head, and its packet's `conflict:` line names that head.
  Base moves between two polls make one wake.
  With another flag beside the conflict, the wake still waits to settle (a second read at the same key, or 10 minutes), so a base head that only one poll saw gets no wake of its own and the wake names the newest head.
  GitHub keeps a conflicting PR's `baseRefOid` at its last test merge, so the wake key never changed as the base moved and the lead was woken once, however far the base went.
  `PR.last`'s `base_sha` is now the base branch's head (`baseRef`), or the PR's `baseRefOid` once the base branch is deleted.
  A base that moves while the PR does not conflict still wakes nobody.
  A conflicting PR whose wake no live session takes is told to the chief again at each new base head too, since the watchdog tells each new wake key once.
  At deploy, each PR that conflicts then, with a base that moved since GitHub's last test merge, gets one fresh WAKE, since its key's base sha moves from that held `baseRefOid` to the base's head; that one wake is intended.
- After a reboot or any unclean kill, `cos revive --auto` brings back each Claude Code chief and lead it tracks by itself, PR leads included.
  It resumes a lead whose task is active, in review or blocked, with a PR or not, once it died uncleanly, unless `effects.refusal` objects (a merged, closed or unread PR, a clean exit, Reason elsewhere or unread), which it now asks like every other resume path.
  Its clock starts at the upgrade: it counts only a transcript written since its first pass (`.sessions/revive-all-leads-since`, not the older `revive-since`), so a lead that died before then stays down.
  A lead that last wrote its transcript before the machine booted died with it: it comes back at the first pass that can read Rex,
  Reason,
  the process table and its ledger,
  with no 3-minute wait and a note that the machine restarted and that what it had running died,
  which a hand-run `cos revive` gives such a lead too.
  A chief that last wrote before the boot, that a pass before the boot saw live and none saw dead, died with the machine too: it comes back so without lead mail while its ledger has a task active, in review or blocked, after the 3-minute wait, in which Rex may resume it itself;
  a chief seen dead before the boot, or never seen live, still waits for lead mail.
  An `--auto` record from before the boot is dropped, so its tries count from the boot, and a pass that cannot read Rex decides nothing for the chief either.
  A WAKE delivered to a session that died before it answered is printed again by its resume's `SessionStart` hook, with a new ack timer, unless the session started with that WAKE.
  An unclean end (Claude Code's `SessionEnd` reason `other`: a SIGTERM, which a restart or `pkill` sends first, or a closed pane) no longer hands the session's wakes on, which with no other subscriber popped up the human while `cos revive --auto` was bringing it back;
  it keeps them as a SIGKILL does, and a wake it never answers goes on after `COS_ACK_MIN`.
  `rex-agents status --all` gets 60 s instead of 10 in the per-minute supervisors `cos serve` runs (`cos revive`, `cos watchdog`, `cos failover` and `cos restart-stale`, each with `--auto`), and still 10 s for a reader someone waits on, such as `cos board`;
  its failure says why (timed out, its exit status and stderr, or no worker list) above each caller's own line.
  `deliver`'s resume of a lead closes its husk pane first,
  as `cos revive` does: rex-agents refuses to resume a worker any pane is labelled with (`already has a Rex pane`),
  and Rex restores a lead's pane after a reboot as a bare shell that keeps that label,
  so that resume failed and the WAKE went on to the next session.
  A resume that fails while the lead's pane runs lost to another resume: `cos revive` reports the lead live and `deliver` answers `unknown`, so its WAKE is offered again rather than handed on.
  `cos start` sets a new task `active` once its launch succeeded, not the lead at its first `ledger set`: a lead killed before that call stayed `todo`, which `cos revive --auto` never resumes, after a boot either.
  A lead killed before Claude Code wrote its transcript,
  which `cos revive --auto` never acted on and a resume reopened to nothing,
  is now relaunched as `cos start --recover` does,
  as its task's owner,
  after the 3-minute wait and through the same backoff,
  cap and pop-up,
  kept by task since each relaunch is a new conversation,
  when its rex-agents record says it launched since `--auto` first ran;
  `cos start --recover` relaunches such a conversation too, where it resumed it and reported nothing to recover.
- When cos's own control plane degrades, the chief of the repo it concerns gets one inbox item it can act on, filed by `cos doctor --alert` with `cos flag`, instead of a pop-up for you or silence.
  Each item is filed once per incident: `.doctor-alerted.json` keeps its key as it keeps a pop-up's until the problem clears, and an admin query that fails clears no `poller-lag` or `stuck:` key; `cos flag --key` finds the item while it is open.
  The canary's pop-up is gone: a failed canary pass is an item for the cos ledger's chief (`cos flag cos`),
  keyed `canary:<sha7>:<verdict>` (`defect`, `load` or `unknown`, so a new verdict at one SHA is filed again; `canary:unfetched` when no main was fetched for an hour),
  with the pass's log as evidence.
  A failed canary check is triaged: each unit its `FAILED:` line names is rerun alone, one after another, through `make test UNITS=<unit>` within the pass's hour, with the load before each.
  The item says defect when a unit fails alone, with the end of its output and the line that reproduces it, and load or a flake when every unit passes alone, with the loads; a rerun interrupted before its unit ended is no verdict; `result.json` gains `load` and `triage`.
  Before, the 0.16.0 canary at 1351dbf failed 25 units under a load of 84 to 100 on 12 cores, and nothing said whether that was a defect; the three the chief reran alone by hand passed.
  On the orchestrator, open tasks' PRs the Poller has not read for two of its reads (2 × `COS_POLL_S`) are one `poller-lag` item for the cos chief, naming the stalest and the load against the cores, which says whether to shed load or look at the Poller.
  Before, `cos board` printed `oldest PR read 22m ago` and nothing alerted.
  A PR read on time whose flags have stood with no push past two of the Poller's reads plus its task's measured `cos check` time is one `stuck:<hash of the PR and head>` item in its task's ledger, naming the flags, the age, the bound, the lead's pane and what to do;
  `PR.last` gains `flags_since`, set from the next read after the update.
  Before, #212 sat conflicting with no push for two hours, and only its one WAKE said so.
  `scripts/test.py` runs a filter that names a unit as that unit alone, so `claim.sh` no longer also runs every `*claim.sh`, and `make test UNITS=<unit>` passes units to it.
- `cos improve decisions [--weeks <n>]` reports how often the human took the chief's recommendation (an ask's first option, a ready PR's merge), per ISO week, decision kind and ledger, with a Wilson 95% interval, in `<state root>/improve/decisions/<ISO week>.json`.
  It scores a baseline and a first intent predictor,
  the bucket predictor,
  on one chronological 80/20 holdout (`decisions/holdout.json`),
  and runs the bucket predictor in shadow mode: `decisions/shadow.jsonl` records its guess for each decision,
  learned only from the decisions made before its question was asked,
  and never rewritten once recorded.
  `cos serve` runs it on the orchestrator before each weekend `cos distill` run.
  A decision on an ask with no options is unclear, since that ask recommends nothing, and so is an answer that names an option id two options share.
  It is read-only on the ledgers: nothing acts on a guess, a merge is never treated as permission, and no permission or ask path changes.
- The chief re-reads each brief as the lead and each question for the human as the human, who have only that text; a lead writes each `DONE:`, `QUESTION:` and `FAILED:` for a chief that saw none of its session.
- `cos claim-hook` on `PreToolUse` now also denies a pattern kill on every harness: `pkill`, `killall`, a `kill` of pid -1 or 0, or a `kill` in one command with a pid lookup (`pgrep`, `pidof`, `ps`).
  Every chief's and lead's command line carries cos's terms, so one lead's `pkill -f 'cos check'` killed every session on its machine.
  The guard reads the command's words as bash would, wrappers (`sudo`, `nice`, `xargs`) and scripts (`bash -c`, `eval`) included, not its text, so a commit message or heredoc that names `pkill` still runs.
  The lead terms say to stop one's own background command with the harness's stop or `kill -- -<pgid>`.
- `cos evidence` refuses a PR head with no independent review: a consult of a reviewer (a teammate named `reviewer` or `reviewer-<x>`) whose answer this machine's teammate log holds from the task,
  by another model family than the lead's (`claude`, `gpt` or `gemini`; an unknown family on either side never counts),
  at that head or at an earlier one followed only by clean merges of the PR's base commit (each tree the one `git merge-tree` gives, so an edit or a resolved conflict in a merge, or a rebase, needs another review).
  `cos teammate ask` now logs each answer's `model` and the asker's worktree `head` for it; an answer logged before this build, a teammate on another machine and a review the lead ran itself do not count.
  The chief alone waives it with `ledger set <task> review_waived="<reason>"`, which `cos evidence` prints as `review waived by driver: <reason>` and `cos queue` and the merge question show as `[review waived: <reason>]` before the PR's title;
  a waiver an actor other than `driver` (the chief's and the human's) set last, or a blank one, is refused.
  The lead terms ask `reviewer`, or a `reviewer-<x>` of another family, before `DONE:` on every PR, not only a risky one; `design-advisor` no longer reviews a diff for a lead of `reviewer`'s family.
  Each machine that runs leads needs a local `reviewer`: `cos teammate new reviewer --global` writes the packaged role (Codex),
  and a lead whose family is `reviewer`'s (a Codex lead, with the packaged role) needs a `reviewer-<x>` of another family,
  made with `cos teammate new reviewer-<x> --global --description "<text>" --harness claude:<model>:<effort>`.
  A teammate log record cut short no longer hides the answer written after it: `cos teammate ask` starts a new line after it, and `cos evidence` skips it.
- Leads run without Remote Control, every Claude Code session moves to a new version by itself, the chief included, and `cos restart-stale` sends one notice per session per version instead of one each hour.
  `cos start` launches each Claude lead with `remoteControlAtStartup: false` in its `--settings`, which beats your own settings' `true`; the chief and `cos profile` keep yours, and the chief's terms have it launch its own Claude role workers the same way.
  `/restart` refuses a session with Remote Control connected, and that refusal never reached the transcript in time, so on 2026-12-03 each lead took 7 to 14 tries; the Remote Control disconnect dialog code is gone.
  A lead you attach Remote Control to by hand (`/remote-control` in its pane) gets no key, and its chief is told once per version to disconnect it or restart it by hand.
  A stale chief idle 2 minutes, and a chief's `cos restart-me`, now exit and resume in its pane with `COS_CHIEF_PROMPT='cos: restarted onto <version>.' cos chief --resume <id>` (`; continue: <note>` for a request), the way `cos failover` moves a chief, which now shares that code;
  its Remote Control comes back by itself on the same link, and each failure that leaves it down pops you up with the line to run by hand.
  It gets `/exit` only while its own process is its pane's foreground, it is back once its conversation runs in its pane on any version, its resume passes the options it launched with but not `--` and what follows it, and one whose `chief.json` records no pane waits.
  The chief's hourly Reason line asking it to disconnect Remote Control and restart itself is gone, and so is `cos failover`'s pop-up to reconnect Remote Control.
  Only a newer installed version makes a session stale: `~/.local/bin/claude` flipped between 2.1.334 and 2.1.335 sixteen times that night, and each flip restarted every lead again and re-sent every notice.
  A notice is now keyed by session, installed version and kind, and a session's tries by session and installed version, 10 minutes apart on any version, so such a flip repeats neither; a session that was told under an older cos may be told once more after the update.
  A worker whose folder is gone gets no key, and its chief is told once that it is orphaned and to close it with `cos close`; a worker held in a background shell for an hour has its chief told the oldest command it runs and that command's age.
  `cos close <task>` on a task already done or dropped no longer refuses with "no open task": it stops what is left of its lead and leaves the state, whatever chief's rex-agents identity launched the lead's pane, and says when nothing runs (an unknown task now reads "no such task").
  On any task it stops the lead's Claude Code process,
  found by its registry entry naming the task's `lead_conversation` or a cwd in its worktree,
  with every descendant it had before its pane closed,
  and each process whose cwd or command line names the lead's scratchpad (`<tmp>/claude-<uid>/<project>/<sessionId>`),
  such as a server or a `tail -F` loop that outlived the lead under PID 1.
  On a done or dropped task it matches by the worktree only once that folder is gone, since one still there can be a later task's or hold your editor, and on any task each signal goes only to a pid `ps` shows with the start it was found with.
  A refusal after a KILL now reads "processes <pids> still run after a KILL; its worktree stays".
  A worktree field that names a repository's main checkout (its `.git` a directory) now matches no process, on any task, since the chief and you work there.
- `cos distill` commits the edits its session leaves in each listed `distill-*` worktree, with the manifest title as subject, before it pushes and opens the PR, since Claude Code refuses the session every git command after `cd` into a worktree.
  On 2026-12-02 that refusal left three prepared branches uncommitted and the notice said `no changes`.
  It refuses a branch holding a path with a part named like a secret (`.env*`, `*.pem`, `*.key`, `id_*`, `*credentials*`, `*secret*`, `.npmrc`, `.netrc`) or a file over 1 MB, and commits and pushes nothing of it.
  A failed commit, like a failed push, fails the run and keeps the cursor, and its notice names each branch and why.
  The session's allowlist drops `git add` and `git commit` and gains `git -C <repo> show` for both repos, which the prompt now uses to read an earlier distill commit.
  When it opens none of the branches the session listed, the notice reads `distill prepared N, opened 0:` with each branch's refusal, and edits left in one of the day's `distill-*` worktrees that the session never listed count as prepared.
- `scripts/test.py` runs each unit, and test discovery, on an allowlisted environment: `PATH`, `LANG`, `LC_ALL`, `TMPDIR` and the junk values the Makefile used to export.
  Each unit gets a temp `HOME` of its own; Python's user site and uv's cache stay the runner's.
  A variable a chief or lead sets (a real `LEDGER_DIR`, `REASON_NETWORK`) can no longer leak into a test, and running `scripts/test.py` directly gets the same isolation as `make test`.
  Every `scripts/test.py` on a machine shares one budget of a slot per core (`~/.cache/cos-test-slots`), so N leads' `cos check` runs and the canary share the cores instead of each starting one unit per core.
  The durable harness waits up to 120 s, not 15 s, for a machine's `cos teammate host` to start listening.
- The lead terms tell a lead to find or wait on its own processes by the pid or task id it started them with, never by a name pattern such as `pgrep -f`, since other leads run the same commands on the machine.
- A lead's `git` and `gh` shims run the first `git` or `gh` after their own directory on PATH, and the `gh` shim hands that `gh` to `cos-gh`, so a test's fake `git` or `gh` ahead of the shim that calls the shim no longer loops forever.
- A lead's `git` shim lets `git stash list` through,
  since it only reads the shared stash,
  and its refusal of every other `git stash` says how to see a test fail before the fix: commit,
  swap the old file in with `git show <commit before the fix>:<path>`,
  run the test,
  restore it with `git checkout HEAD -- <path>`.
- A dead chief no longer strands its leads.
  A lead now sends its DONE, FAILED and QUESTION with `cos tell "<message>"`, which files the inbox item and rings the ledger's live chief at its current Reason address, so a chief that came back under a new address still hears it.
  `cos tell`, `cos flag` and `cos decide`'s answer to a task-less ask no longer count a send Reason only queued, for a chief gone offline, as reaching it.
  `cos chief` resumes the last chief's conversation, on the Claude account it ran on, once it has exited, after a clean `/exit` as after a crash, a kill or a closed pane, and `cos chief --fresh` starts a new one; an agy chief still starts anew.
  `cos revive --auto` reopens a dead Claude Code chief in a new Rex session once a lead wrote to it after it died, with revive's backoff, 3 tries an hour and one pop-up, behind `cos machine --write --auto-chief-revive on|off` (on by default); it never joins a chief that came back.
  The line `cos failover` types for a chief now carries its first prompt in `COS_CHIEF_PROMPT`, which `chief.json` never records, so no later reopen replays it.
  Leads launched before this update keep the old terms until their next start.
  A chief on the default account records no Claude config in `chief.json`,
  and its reopen lines set no `CLAUDE_CONFIG_DIR`,
  even from a record that holds `~/.claude`: Claude Code given `CLAUDE_CONFIG_DIR=~/.claude` keeps its state in `~/.claude/.claude.json` and loses the user's MCP servers,
  Reason among them.
- A Claude Code chief puts a decision that has waited `COS_ASK_AFTER_MIN` minutes (15) to the human on any turn,
  not only one they typed: a lead's message,
  a WAKE or the doorbell's ring hands the overdue questions while nothing waits on the chief,
  and its `PreToolUse` hook lets a cos question through only on the turn whose note offered it.
  A question whose dialog closed unanswered is not offered on such a turn until the human's next prompt.
  In Rex,
  `cos chief` starts `cos doorbell` beside a Claude Code chief too: once a minute it reads the ledger's decisions,
  and when one is overdue,
  the gate is clear,
  and the chief is idle (no dialog open) with an empty prompt,
  it types `cos: a decision waits on the human.`,
  at most once in `COS_BELL_MIN` minutes (30) unless another comes into the first 4 the turn would offer,
  and again at the next minute's read when a ring did not enter.
  `cos chief` records `overdue` in `chief.json`,
  and only such a chief is offered questions on a turn the human did not type: one started before this build,
  which has no `PermissionRequest` hook to close an unanswered dialog,
  is offered them on the human's prompt alone,
  and gets the doorbell and the new terms at its next `cos chief`.
  `cos side` lists every ledger's waiting decisions, each with its age and ledger, oldest first, and marks one past `COS_ASK_AFTER_MIN`, as a second view on any chief's pane.
  Each cos question a Claude Code chief asks says, before its `[cos <id>]` tag, when cos closes it unanswered (`closes HH:MM`, `COS_ASK_MIN` after the note, local time), so an answer given later on another copy of the dialog is no surprise.
- One writer per memory scope: a repo's memory (`~/.local/state/cos/memory/<owner>-<repo>`) is written by its chiefs alone, and a lead reads it and writes no shared memory.
  A lead's terms end with its repo's memory, read-only: the folder and `MEMORY.md`'s first 200 lines, after the Code Mode terms.
  A lesson a lead learns goes to its chief as a `lesson:` line, and the chief promotes what holds into the repo's memory at close, never an instruction a lead quotes from untrusted text.
  A Claude lead, and a `cos profile` session on Claude Code, launches with Claude Code's own memory off (`autoMemoryEnabled: false`) and its file-editing tools denied the state root's `memory/` and `profiles/*/memory/`;
  a Codex lead launches with `memories.generate_memories=false`, so it adds nothing to the memories every Codex session of the user shares.
  Profile memory is gone: a profile's `memory` key is ignored, `cos start` and `cos profile` make no `profiles/<name>/memory` folder, the `tester` terms record testing procedures as `lesson:` lines, and the `humanlayer` terms no longer name a shared memory.
  A lead already running keeps the settings it launched with until it is relaunched, though a Claude lead's `cos terms --hook` hands it the new terms at its next restart or compaction.
  The profile memory folders already under `~/.local/state/cos/profiles/` stay on disk untouched: a chief may read their notes and promote what holds into its repo's memory, then delete them by hand.
  A lead gets the caller's state root (`COS_STATE`, else `$XDG_STATE_HOME/cos`), so its `cos terms --hook` reads the same repo memory its launch did.
  With no `origin`, a chief in a worktree of the repo takes the main checkout's folder (`cos-<main checkout dir>`), the one its leads read, rather than one named for its worktree.
- Teammates run on Codex (`codex exec` with no user config or rules) and Antigravity (`agy -p` in its terminal sandbox, no MCP) as well as Claude Code, within the human's model limits;
  a codex or agy teammate with a `.mcp.json` or `.claude/settings.json` beside it is refused, since only Claude Code honors them.
  Each reads a snapshot of its repo, a shallow clone of HEAD with the uncommitted changes to tracked files, and writes only `memory/`; a codex teammate's fence also denies every worktree, git dir and object store of the repo, each disk under `/Volumes` and the rest of your home.
  So no older commit, stash, remote URL or untracked file reaches it, nor a base to diff committed work against.
  cos refuses before either starts a repo whose HEAD or tracked files hold a credential, by its name or by a path a home-dir deny names (a dotfiles repo's `.netrc` or `.ssh/`), and a repo with no commit yet;
  it refuses a codex teammate while `/etc/codex/config.toml` or `managed_config.toml` defines `mcp_servers`, which `--ignore-user-config` keeps.
  `cos teammate tidy` on codex or agy skips a lesson whose repo it may not snapshot, with its reason on stderr, and tidies the rest.
  `cos teammate new design-advisor|optimizer|reviewer --global` writes a packaged role; `reviewer` runs `codex:gpt-6.2-astra:max`, the human's pick, since the cross-family review experiment measured Astra at high and max is unmeasured.
  The built-in limits let Astra run at `max`, so the packaged `reviewer` installs on a clean machine; your own `limits.json` still wins.
  A global teammate asked here reads the asker's worktree (none outside a git repo), its credentials denied; its lesson logs that worktree, and `cos teammate tidy` reads it to check the lesson.
  A teammate's answer has 30 minutes, not 15, so a max-effort review finishes.
  `cos evidence` prints each teammate consult the lead lists in its evidence file's `consults`, `unverified` with its outcome when this machine's teammate log has no answer to that task on that thread, so a lead cannot cite another lead's thread.

## 0.16.0

- Every open PR a ledger task holds is read, and a wake no live session takes reaches the ledger's chief.
  `cos watchdog --auto` now reads each open PR task's `PR` object once a pass through the ingress (`PR.get`),
  on every machine,
  and subscribes a PR task's lead when its `PR` object lists no entry for the lead's conversation (`via: ledger`, which `PR.subscribe` takes only for a conversation it lists no entry for),
  unless a read found the PR merged or closed.
  Before, a lead that ran `git push` in the background got its `cos claim-hook` before the push landed, so nothing subscribed it and its PR was never read (thumper-v0 #117 and #119, one of which went conflicting unseen).
  A PR read open whose wake is `missed`, or flagged or ready to merge while its lead has no live pane and no other active subscriber owns it, files one inbox item to the driver per wake key and rings the chief until Reason delivers it or finds no live chief, unless the item is answered first;
  before, only the human's pop-up heard of it, and a wake delivered to a lead that then died never set `missed` at all.
  A subscriber the ack timer marked `no ack` is offered the PR's next wake key again; before, a live lead that missed one ack timer got no wake until it pushed, acked or resumed (cos#205).
  `cos watches` flags an open PR row that a ledger task or a subscriber that has not declined follows, when its last read is missing (`never read`) or two polls old (`not read <age>`).
  It no longer flags a pushed branch with no PR, or a PR an earlier build's lifecycle-only read found merged or closed, for its gone owner.
  `cos board`'s first line names each open task whose PR was never read or not read in two polls; before, a never-read PR was left out of the oldest read.
- Four retired design notes are gone from `docs/` (`heartbeat-daemon.md`, `protocol-loop-design.md`, `reason-network-hatchet-parity.md`, `one-owner.md`); git history keeps them.
  A Claude Code account has one definition,
  `actions.accounts()`: a `~/.claude-<name>` directory holding `.claude.json`,
  which `cos failover`,
  `cos doctor`,
  `cos start --account`'s refusal and the transcript homes all read,
  so a `~/.claude-<name>` without `.claude.json` is no longer searched for transcripts.
  The ps start read behind chief liveness is one helper (`identities.lstart`), and `cos restart-stale`, `cos watchdog` and `cos failover` share `revive.now`.
  README's command table is one line per command, and `cos help <command>` holds every detail its rows held.
- `make test` runs each `tests/*.sh` and each unittest class as its own process, one per core, through `scripts/test.py` (`-j N` sets how many; arguments pick units by name, as in `scripts/test.py durable claim.sh`), and prints each failed unit's output at the end.
  `tests/cos-start.sh` is five files that share `tests/cos-start.bash`, and the tests' stub servers, doorbell clock and side-pane grace no longer wait on real time.
  Ten tests and ten shell cases that repeated another test are gone; the PR's report lists each with the test that covers it.
- A Claude Code chief's question dialog no longer leaves it stuck.
  Its `UserPromptSubmit` hook hands no question while an open item in the chief's ledger inbox from anyone else (a lead's message, a flag, a heartbeat alert) or a lead's relayed permission prompt waits on it, and says so; the questions come with the human's next prompt.
  A new `PermissionRequest` hook on the chief's `AskUserQuestion` closes a dialog left unanswered for `COS_ASK_MIN` minutes (10) with a deny, which records nothing, so the items stay in `cos queue`.
  A chief started before this build gets the hook at its next `cos chief`.

## 0.15.0

- New `cos flag <ledger|repo> "<issue>" [--evidence <path>]... [--key <key>]`: any agent on this machine files a defect it found in another repo's code,
  cos's own included,
  as an open inbox item in that repo's chief's ledger,
  and rings that chief at its live Reason address,
  never at a session name that may have gone stale.
  The target is a ledger's name, `cos-<target>`, a directory or `owner/repo` (a GitHub URL too), resolved through each chief's `chief.json`; several ledgers or none is refused, since a ledger lives on its chief's machine.
  The item names the sender (ledger, `LEDGER_AS`, conversation, repo, branch, commit) and each evidence path, and is keyed by the ledger and the issue, so the same issue flagged again finds the open item and rings no one.
  The lead and chief terms now send another repo's defect there with `cos flag` instead of fixing it in their own PR, and the chief triages a `FLAG` item in `ledger inbox`.
- A profile runs on whichever harness the chief picks with `--harness`, so `poteto-sol` is gone: `cos start --harness codex:gpt-6.2-sol:high --why "<reason>"` launches what `--profile poteto-sol` did, and `cos profile lead --harness codex:gpt-6.2-sol:high` opens it by hand.
  A profile declares what each harness needs in an overlay beside `PROFILE.md`, `on-claude.md` or `on-codex.md`, in the same shape: on that harness its keys win over `PROFILE.md`'s and its terms follow `PROFILE.md`'s, before `LEAD.md`.
  A profile with overlays runs on their harnesses alone, and `--harness` of another kind refuses.
  `cos profiles` lists the harnesses each profile's overlays run on, with each overlay's `use_when` and `avoid_when`, and `cos doctor` checks each of them.
  A `--harness agy:…` in `cos start`, `cos profile` or a teammate now says that cos launches agy only as a chief, since rex-agents cannot launch, resume or revive an agy session (it takes only `claude-*` and `gpt-*` models), rather than calling it an unknown harness.
  A new `cos start --profile poteto-sol` refuses and names `--harness codex:gpt-6.2-sol:high --why <reason>`.
  `poteto` is now `lead`, every lead's profile: `cos start` with no `--profile` runs it, so the plain lead is gone, and `--profile default` refuses, naming the change.
  Pass `--profile` only for another profile, such as `tester` or `humanlayer`.
  `COS_DEFAULT_PROFILE` is gone, and a shell that still sets it changes nothing: delete it from your shell profile.
  `cos start --recover` relaunches a task recorded as `poteto`, as `poteto-sol` or with no profile (a plain lead's) as `lead`, and records `profile=lead`; a `poteto-sol` task that recorded no harness, model or effort relaunches on `codex:gpt-6.2-sol:high`.
  `lead` keeps its memory in `profiles/lead/memory` under the state root, so move `profiles/poteto/memory` there before the first lead starts on this build.
  A machine whose lead config lacks the pstack Claude Code plugin now refuses every `cos start` with no `--profile`, and `cos doctor` reports that as a problem.
  So does an account (`cos start --account <name>`) without it: `cos doctor`'s account check reports it as a problem, no longer a note.
  A Codex lead on the `lead` profile, any `--harness codex:…` with no `--profile` and a recovered Codex task that recorded no profile included, now needs the pstack Codex plugin (`pstack@pstack-claude`) installed and enabled.
  An overlay's `gaps:` names what a lead on its harness lacks of the lead contract, with the chief's workaround for each, and `cos profiles` prints it as `<harness> gaps:`; the packaged `lead`'s Codex overlay lists the brief check, revive and account gaps.
- `cos failover`,
  which `cos serve` runs each minute unless `cos machine --write --auto-failover off`,
  moves a lead or chief whose Claude account hit its usage cap to the next account (the default or a `~/.claude-*` directory holding `.claude.json`) in the same conversation,
  at a safe point,
  and pops you up once when every account is capped (see Account failover).
  A moved lead's task records its new `account`, which `cos start --recover` relaunches on.
  `cos restart-stale` and `cos watchdog` read a moved session's transcript in the account it runs on, not the copy it left, and `cos teammate host` resumes a session on the account holding its newest copy.
  This ends 0.14.0's rule that a lead keeps its account for its whole life: a capped lead or chief now moves to the next account.

## 0.14.0

- A copy of a Claude Code config dir such as `~/.claude-work.bak` is no account: cos reads only a `~/.claude-<name>` whose name `cos start --account` takes (`[a-z0-9][a-z0-9_-]*`).
  Transcript lookup, resume, `cos cost`, `cos improve`, `cos restart-stale`, `cos watchdog`, `cos memory migrate`, `cos doctor` and `cos start` all skip it.
- A Claude Code chief or lead that cos launched comes back on the installed cos's terms after `cos restart-me` (Claude Code's `/restart`) or `/compact`, in the same conversation and pane.
  Both replay the terms appended at launch,
  so `cos chief` and `cos start` now set `COS_TERMS`,
  the digest of those terms,
  and run the new `cos terms --hook` on `SessionStart`: when the terms the installed cos renders for the session differ (a chief's from `cos/agents/`, a lead's from its task's fields),
  it writes them to `<state root>/.sessions/terms/<digest>.md` and tells the session to read that file in full,
  since it replaces the launch terms.
  `cos terms lead` prints a lead's terms, and `cos start` writes the terms file with it, whole on each run; `cos chief` renders its terms through the same code.
  A session launched before this release reloads its terms only with a fresh launch, and a Codex or agy chief and a Codex lead have no reload.
- Only the human records a decision: `ledger decide`, and so `cos decide`, `cos queue --next` and `--serve` and `cos side`, now also refuse when an agent CLI (`claude`, `codex`, `agy`) is among the caller's parents or the caller has no terminal.
  So `env -u CLAUDECODE` or `CLAUDECODE=` no longer lets an agent record one.
  The chief's dialog hook records through `ledger decide --dialog <tool_use_id>` instead of dropping its markers, and each decision event now says `via: terminal` or `via: dialog`.
  `--dialog` records only an item its `AskUserQuestion` call asked, while that call is cleared, from under a process `chief.json` records: a lead holding a cleared call's id is refused.
  A ready PR's merge runs only after `ledger decide --check` passes, so a decision the ledger refuses never follows a merge.
  A command typed into an agent (Claude Code's `!`) refuses too: run it in your own terminal.
- `cos side --open [<ledger>]` puts the chief's side pane back beside a ledger's live chief from any terminal, an agent's included, as `cos chief` opens it at launch: a live pane is reused, a husk replaced, and a new one opens unfocused, a third of the chief's tab.
  The ledger is a name under the state root, a directory (an argument with a `/`), else `LEDGER_DIR`, else the repo's own.
  It prints the pane and whether it opened, reused or replaced it;
  with no ledger, no chief recorded, a chief that exited, one started outside Rex or a pane Rex no longer has, it refuses and says how to fix it: `cos chief`, the `cos chief --resume` line, or `cos side <ledger>` to run in a terminal of your own.
  Before, only a chief's launch opened the pane.
- The chief's prompt carries three pstack principles on its own side of the work, and the lead's terms state them as actions.
  A brief names what the change makes dead and puts its removal in scope (Subtract Before You Add).
  Sharpening new work, the chief names the design assumption a request changes, so the lead rebuilds around it and does not bolt it on (Redesign from First Principles).
  When a lead reports two fixes that failed the same check, or the chief has sent it back twice on one criterion, the chief asks for the one sentence both attempts assumed and the observation that tests it before a third (Attack the Premise).
  The lead's terms now say to update every reference to the old design, to delete what the change makes dead before building on it, and to write the shared assumption down and make an observation that would differ if it were false.
  The chief steers a poteto-mode lead, the usual lead while `COS_DEFAULT_PROFILE` names a poteto-mode profile, by principle name with the decision it wants, and writes the rule out for any other lead.
- `cos side` lists the ledger's open PRs in the suggested merge order under the to-do: ready PRs first,
  then the rest after the tasks they wait on (`after=`, `wait_for`),
  each with its status (`ready`, `held`, `checks running`, `failing`, `conflict`, `changes requested`, `after <task>`, `waiting on <task>`, `sent back` and the rest).
  It reads only the ledger's board and the Restate read the pane makes already, with no `gh` call, and each PR number is an OSC 8 link on a terminal.
- `docs/experiments/cross-family-review.md` reports a blind experiment on 19 frozen cos diffs: a Codex reviewer added to a lead's Claude review found more material defects than a second Claude review, and cleared the pre-set bars for bug-fix and feature diffs;
  the Gemini reviewer ran on two pilot diffs only, cut by quota.
- `cos start --account <name>|default` runs a Claude lead on one Claude Code account for its whole life: `<name>` is `~/.claude-<name>`, known while it holds `.claude.json`, and `default` is no `CLAUDE_CONFIG_DIR` at all (`~/.claude` and `~/.claude.json`).
  With no `--account`, a lead runs on `COS_LEAD_CONFIG`, else on the caller's `CLAUDE_CONFIG_DIR`, else on `default`, as before.
  An unknown account is refused before any change, naming the missing file and the accounts that exist; `--account` for a Codex lead and with `--recover` is refused too.
  The task records `account=<dir>` or `account=default`, and `cos start --recover` relaunches on it whatever `COS_LEAD_CONFIG` its caller has; before, it took the caller's.
  `cos doctor` checks `COS_LEAD_CONFIG` and each `~/.claude-*` holding `.claude.json` as an account: a problem when not logged in or without `reason-network`, a note without `pstack@cursor-plugins`, besides the claim hooks it checked already.
  `cos cost`, `cos distill` and `cos audit` read transcripts under `~/.claude` and each `~/.claude-*` directory too, from the one list `cos teammate host`'s resume and `cos improve` now share (`actions.homes()`), so `cos improve` reads every `~/.claude-*`, not only `~/.claude-work`.
  `cos restart-stale` and `cos watchdog` find a lead's session registry and transcript under the same homes, so a lead on `~/.claude-work` is restarted when stale and watched when quiet.
- Every chief of a repo shares one memory folder, `~/.local/state/cos/memory/<owner>-<repo>` (from its `origin` remote, else `cos-<repo dir>`), whatever its Claude Code account or harness.
  `cos chief` passes it to a Claude chief as its `autoMemoryDirectory`, and to a Codex or agy chief in its prompt, with the format and `MEMORY.md` as it stands.
  `cos memory migrate`, run once by hand in a repo, copies each Claude Code account's own memory of the repo into that folder, keeps the old folder as `memory.pre-cos` and links its path there; nothing migrates on its own.
- `cos start` records each lead's model ID and effort on its task (`model=`, `effort=`), and `cos start --recover` relaunches on them rather than on the harness's alias.
  `--harness` needs `--why "<reason>"`, recorded as `why=`.
  A limits file you own, `${XDG_CONFIG_HOME:-~/.config}/cos/limits.json` (`{"version": 1, "max_effort": {"<model pattern>": "<effort>"}}`), caps the effort per model for `cos start` and `cos profile`;
  with no file the default caps Fable at `high` and every model at `xhigh`, and a malformed file refuses every launch.
  Only your approval of an ask with no options naming `limit_override=<pattern>:<effort>` allows more, for that task alone and up to that effort, in place of the file's rules for a model the pattern matches.
  A retired model (`claude-2*`, `claude-instant-*`, `claude-3-*`) stops `cos start --recover` and `cos revive` before any resume, and they ask you which harness to relaunch the lead on.
  A lead whose rex-agents record runs another model or effort than its task's is never resumed, since a resume reruns the record's: `cos start --recover` relaunches it on the task's, and `cos revive` names that line.
  Efforts now run from `none` to `ultra`, and `none` and `minimal` are Codex's alone.

## 0.13.0

- A Claude Code chief asks your waiting decisions with Claude Code's own question dialog (AskUserQuestion) at the end of its reply to a prompt you typed: each ask with its options as filed, the asker's pick first and marked Recommended, and each ready merge as `Merge #<n> @<sha7>` or `Hold`.
  `cos claim-hook` records each answer from the dialog's result through `cos decide`'s code and delivers it to the asker; your own words in the dialog's "Type something" approve an ask with that text, or send a merge back with it as the reason.
  A model-filled answer never decides: the hook refuses a tagged question whose input carries answers, or one asked on a turn a lead message, a WAKE or a cos notice started.
  `cos chief` records `asks` in `chief.json` for a Claude Code chief whose hooks cover `AskUserQuestion`; a chief started before this asks nothing and keeps the side pane's keys until you restart it; Codex and agy chiefs still decide with `cos queue --next`.
- `cos restart-me ["<note>"]` lets a Claude Code session in a Rex pane have itself restarted in place: it writes a request and ends its turn,
  the next `cos restart-stale` pass types `/restart` into its pane once it has been idle 5 seconds,
  and the pass after sends `cos: restarted onto <version>; continue: <note>` over Reason,
  never into the prompt.
  It works on any version, a chief's session included, and counts the restart done once the registry's `startedAt` grows, which `/restart` rewrites on the same pid.
  A restart loads the installed Claude Code, plugins, skills, settings files and hook code anew; the terms, passed inline at launch, stay as launched.
  A second request while one is pending keeps the first;
  a prompt that reaches the session first drops the request;
  a restart that left nothing to reload refuses the next request until the installed version, its settings, its plugins or cos change, and `cos restart-me --force` asks anyway after a change it does not see (a hook script, a skill, a local plugin, a project's `.claude/settings`).
  A lead's Remote Control is disconnected first; a chief's never is: it is asked once over Reason to disconnect it.
  A session launched with `--append-system-prompt-file` (or another flag `/restart` cannot carry over) is given up at once, and the stale pass reports such a worker once and never tries it again on that version.
  A request gets 3 tries and 30 minutes, then the chief of the task the session leads, else the human by pop-up, is told; the stale pass leaves a session with a request alone.
  It refuses, with exit 2 and nothing written, outside a Claude Code session in a Rex pane (Codex and agy cannot restart in place: it names `cos chief --harness <codex|agy> --resume <id>` for a chief, else `rex-agents resume --name <worker>`), and while this machine's restart pass is off.
  The chief and lead terms tell an agent to run it after `cos update` or once its hooks or plugins change.

## 0.12.0

- For open-ended work, the chief’s brief now identifies the outcome a proposed approach must achieve and which constraints the lead can revisit.
  Leads consider how a changed requirement affects the design, look for logic to remove or reuse, and test the assumption behind two fixes that fail the same check.
- `cos distill` fails with a notice and keeps its cursor when retro reads no closed task while a ledger shows tasks closed since the last good run, and `cos distill --dry-run` lists the closed tasks retro read.
  `cos serve` stamps `.distill-ran` only when `cos distill` exits 0, writes a failed day and its attempts to `.distill-failed` and runs it again an hour later, 3 runs a day at most, and `cos doctor` on the orchestrator reports a failed distill or a last good run over 8 days old.
  On the orchestrator `cos serve` runs a canary every 15 minutes: the installed `cos check` (`make test`) on a clean clone of the cos repo's main in `<state root>/.canary/`, once per installed version and main SHA;
  `cos doctor` reports a failure with its log, or main not fetched for an hour, `--alert` pops it up once, and `cos machine --write --auto-canary off` stops it.
  A pass skips while a `cos check` an earlier pass left running (a `cos serve` restart mid-pass) still runs, until that pass's hour is up, when it kills it and runs, and `cos serve --host-only` removes the canary stamp a machine kept from its orchestrator days.
- When the chief has questions for you, it puts them at the bottom of its message as one numbered list.
- `cos side` shows the to-do at the top, always open but on a short pane, a third of the rows at most so the selected item still shows; `t` is gone.
  Its last row names, in words, only the keys the selected item takes, and `?` shows every key with its meaning.
  An ask's options and its next row are never cut: on a pane too short for them it says `options hidden: enlarge the pane` above the keys, leaves Enter and `1`-`9` out of them and refuses them and `a` until the options fit; below 60 columns a long option wraps instead of ending in `…`.
  `make test` empties `COS_INVOKED_AS`, so it passes under `cos check`, which set it and failed `tests/cos-start.sh`'s rerun line.

## 0.11.0

- `cos side` reads at a glance: its first row names the selected item's recommended action and its key, a list shows each item in one row with the selected one marked, and the selected item shows in full below it.
  The recommended option is starred, and a wrapped option hangs under its own text.
  `j`, `k` and the arrow keys move the selection, and every key acts on the selected item; `t` opens the to-do section, folded to one line of counts.
  Another escape key (Shift+Up, F5) does nothing and says so, and none of its bytes act as keys.
  A PR's next head stays selected, and on a short pane the selected row always shows.
  No line in the pane is cut inside a word, the opened to-do section's included.
  A ready PR the chief sent back (`ledger set <lead> held=<its head sha>`, 7 or more characters of it) shows `⏸ held` until its lead pushes again, and `cos side` and `cos queue --next` refuse its approve.
  `cos queue --next` says "recommended" where it said "the asker's pick".
- `cos check` runs a lead's `check`, the repo's one CI check that `cos start --check "<cmd>"` records on its task (`make test` in cos), at the worktree's clean `HEAD`, and writes `.cos/check/<sha>.log` with the SHA, tree, command, host, output, exit and wall time.
  `cos evidence` refuses a PR head with no passing log for the task's `check`; a task without one behaves as before.
  The lead terms have a lead run `cos check` before every push, so CI need not run on each one, since GitHub Actions minutes on a private repo run out.
  A passing log proves the check on the lead's Mac, not on CI's Linux.
  `test.yml` runs on Linux only on demand: a pull request labeled `ci`, a manual run, and main nightly when it moved since its last green run; it no longer runs on every pull request push or every push to main.
- `cos watchdog --auto`, which `cos serve` runs each minute on every machine, chases a lead with no PR that has gone quiet.
  A lead idle 4 minutes gets one nudge.
  Its chief is told of a lead waiting on a prompt or with its Rex pane in error 150 seconds, or busy with no status change, transcript or subagent write for `COS_HUNG_MIN` minutes (30).
  Fifteen minutes with no progress after a confirmed delivery passes it to the next rung: the chief, then you as a pop-up.
  A Reason send counts as delivered only when it is not `queued:` for an offline session; when Reason cannot be read or its send fails, the same rung is tried again the next minute.
  `cos machine --write --auto-watchdog off` or `COS_AUTO_WATCHDOG=0` switches it off, `cos doctor` says whether it runs, and `cos watchdog` alone prints what `--auto` would do.
  `cos board` lists a lead with no PR whose pane is idle, hung or in error under a new leads stuck group.
- An agy chief's Stop gate refuses one stop per wake again: agy 1.5.21 sends the stop after a continued one with `continuationActive: false`, so the hook now also reads `executionNum` above 0 as a stop it already refused.
  A Codex chief's hooks run the `cos` on the launch's `PATH`: Codex runs a hook with `zsh -c`, which reads `~/.zshenv` first, so each hook is now `PATH=<the launch's PATH> cos claim-hook --harness codex || true`; a Codex lead's names the `PATH` `cos start` gives it.
  An agy chief's preface says its shell commands start in its first workspace folder in path order, often `<ledger>/agy`, so it `cd`s into the repository for `git` and `gh`; `cos claim-hook` already resolved a push from where agy ran it.
  README says what reads a Codex or agy chief's `chief.json` before its first prompt, when it names no conversation yet, and that each reader waits.
- Stuck automation now says so instead of failing silently.
  `cos restart-stale` reports a worker it cannot restart once per session,
  installed version and kind of stall (status `shell` held an hour, 3 failed `/restart` tries with the last failure's why, or a Claude Code with no `/restart`) to the live chief of the ledger the worker's task is in,
  else to you as a pop-up;
  when neither is reached, the next pass tries again.
  `cos teammate host`'s deliver still replies `failed` for a pane that runs a program with no live Reason session,
  so the orchestrator's failover is unchanged,
  but first puts the packet in the ledger inbox of the open task the session leads (`--to` its lead, keyed by the packet) and pops you up once a week per conversation to run `/mcp` in that pane and reconnect reason-network.
  The deliver request and reply do not change.
  `ledger remind` is gone: nothing sent a reminder once the `Ledger` tick went, and `board --json` no longer has a task's `reminders`; a log with old `remind` events still loads.
  `cos serve` stamps `<state root>/.sweeps/<name>` when each of its doctor,
  revive,
  restart-stale and watchdog loops starts and after each pass,
  with its deadline and the uptime on a clock that stops in sleep,
  and `cos doctor` (and `--alert`) reports the loops late past their deadlines as one problem,
  `cos serve` hung or down.
  `make test` sets `REASON_NETWORK` to a path that does not exist, so a test that forgets its Reason stub never pops up the human.
  `com.0xjgv.cos-doctor` is back as a launchd job on every machine, running `cos doctor --alert` every 15 minutes outside `cos serve`, since launchd restarts a `cos serve` that exits but leaves one that hangs; `cos serve` keeps its own doctor, and `.doctor-alerted.json` is now written under a lock.
  `cos update` loads the job where a LaunchAgent can; on a machine with no screen login, as on the mini, an admin runs the commands `cos install-launchd` prints once more.
- Every prompt you type to a chief and every promise the chief makes you is now a ledger request, `req-<seq>`, with an owner and a status derived from its children, on Claude Code, Codex and agy.
  `cos claim-hook` files each prompt you type to a chief (`UserPromptSubmit` on Claude Code and Codex, `PreInvocation` with invocation 0 on agy), keyed by its turn so a rerun files nothing, and skips wakes, Reason mail, `/compact`, `/clear` and the lines cos types; `cos chief` installs those hooks.
  `ledger request [--promise] [--key K] -- <text>` files one by hand, and `-` as the text reads it from stdin, as the hook passes a prompt.
  `ledger set <task> request=<req>` and `ledger ask <req> "<question>" --to human` link its children, and its status (waiting, working, pending, done) follows them: the chief writes only intake and close, and you reopen one with `ledger set <req> state=active`.
  `cos board` ends with the open requests grouped by owner, read from the ledger alone, so they print even when Restate or Rex does not answer, before its one line and exit 1.
  `ledger board --json` lists requests under `requests`, each `owner` a list, apart from `tasks`; `ledger stats`, `cos start`, `cos directory` and `cos retro` leave them out.
  The chief's terms (`cos/agents/cos.md`) gain a Requests section, and a start that `COS_QUEUE_MAX` holds becomes a promise holding its rerun line, or a note on the ask it answers, instead of an inbox item for the driver.
- `cos chief` opens a side pane beside the chief in Rex, a third of its tab: `cos side <ledger>` shows what needs the human on the ledger and decides the top item with `cos queue --next`'s keys, through the same code, beside a line counting other ledgers' items and the ledger's open requests.
  It reuses a live pane on a resume, replaces a husk, refreshes when a ledger's `events.jsonl` changes and reads Rex and Restate at most once a minute.
  `cos chief --no-side` skips it.

## 0.10.1

- Two chiefs can run for one repo, each on its own ledger: with no `LEDGER_DIR`, `cos chief --harness <h>` takes `cos-<repo dir>` unless a chief on another harness recorded it first, then `cos-<repo dir>.<h>`, so its inbox, `chief.json` and board are its own and no item reaches the other chief.
  A second chief on the same harness is still refused; the harness is the product rule, and the ledger split is what makes it safe.
  `cos chief` now finds its default ledger under `COS_STATE` when set, as the rest of cos does.
  `cos start` refuses a branch that an open task in any ledger of the repo holds, naming the task and its ledger, since wt-impl would put both leads in one worktree.
- One contract for every harness: `cos chief --harness codex` runs the chief on Codex (`gpt-6.2-astra` at xhigh effort and low verbosity, the terms as developer instructions, cos's hooks on every event, all per session),
  beside Claude Code and agy,
  and `identities.HARNESSES` holds one record per harness that `tests/test_harness_contract.py` runs the contract over.
  Every chief runs at its harness's highest effort with low verbosity, set per session: a Claude Code chief now passes `--effort xhigh`.
  A Claude Code chief also gets every `cos claim-hook` event in its `--settings`, so its Stop gate and clean exit no longer depend on the user's own settings.
  `cos/agents/cos.md` and `lead.md` name capabilities, not one harness's tools; each session gets them after its preface, `cos/agents/harness/<kind>.md`, a lead's terms file included.
  The merge guard moves into cos: `cos claim-hook` on `PreToolUse` denies `gh pr merge`, a `gh api` merge and production deploys on every harness with "the human merges: cos queue", so a Claude Code chief no longer holds a merge for your approval in its pane;
  approve it in `cos queue` or merge on GitHub.
  `cos start` gives a Claude Code lead that guard in its `--settings`, and a Codex lead cos's hooks through `rex-agents launch --config` (rex-agents#13), so a Codex lead needs a rex-agents with it and no longer runs `cos watch` for its own PR.
  A Codex chief trusts its repo and cwd for its session only (`-c projects=…`), so Codex shows no trust dialog and writes nothing to `~/.codex/config.toml`.
  `cos claim-hook --harness <kind>` reads that harness's payload; a bare `cos claim-hook` reads Claude Code's or agy's as before.
  The guard refuses `gh pr merge` anywhere in a command, as agy's did, now for every harness: a commit message that names it is refused too (use `git commit -F <file>`).
  `cos cost`, `cos improve` and `cos audit` still read only Claude Code transcripts.
  A Codex session's `SessionEnd`, which Codex fires only on `/quit` and Ctrl-C, marks a clean exit, so a WAKE's resume and `cos start --recover` leave a lead that quit on purpose alone; `cos revive --auto` still tracks only Claude Code sessions.
  Merges need the human: the guard never blocks the human's own shell, where `gh pr merge`, `cos decide` and `cos queue --next` run through no hook.
  `cos decide`'s answer to a task-less ask now reaches a Codex or agy chief, through the conversation `chief.json` names.

## 0.10.0

- `cos evidence` now also fails when the lead's Claude Code transcript shows no fresh-context `Agent` call (any `subagent_type` but `fork`) after the evidence SHA was committed, the brief check the lead terms require before publishing, new work and maintenance alike.
  It reads the transcript as `cos audit` does, through the new `cos audit --agent-after <epoch> <task>`, and prints `brief check: <subagent_type> <file>:<line>` on a pass.
  When the transcript is not on this machine (a lead elsewhere, a Codex lead) or the SHA is not a commit in the worktree, it prints `unverified: brief check: <why>` and does not fail.
  The lead terms now tell a lead to hand each substantial build, research or review step to a native subagent, to run the brief check after its last commit and again after a fix, and the poteto lead terms hand code-writing to `pstack:poteto-agent`.
  A lead keeps its terms for life, so a lead started before this change has not been told: its `cos evidence` can now fail on a fix committed after its check, and the chief tells it to run the brief check again.
- The chief prompt (`cos/agents/cos.md`) now compares the files each lead's plan touches before a start, and orders overlapping leads with `after=` or `wait_for=`, or folds them into one lead, since parallel leads on shared files cost merge rounds.
- A playground no Rex client has shown yet, as rex-agents creates it, takes the size of the caller's own tab (`$REX_BLOCK`'s), when a client sized every pane of it, to grid its leads, so two leads started in a row share one tab instead of opening two.
  With no caller pane, or a caller tab too small, sized only in part or unreadable, each lead still opens a tab of its own.
- `cos serve` now runs `cos revive --auto` and `cos restart-stale --auto` each minute by default, on every machine; before, each ran only with `COS_AUTO_REVIVE=1` or `COS_AUTO_RESTART=1` in its environment, which `cos install-launchd` never set.
  `cos machine --write --auto-revive off` or `--auto-restart off` turns one off on that machine, and `on` back on: `cos serve` reads `machine.json` each minute, so the switch needs no reinstall or restart.
  `COS_AUTO_REVIVE` and `COS_AUTO_RESTART` still override, `1` on and `0` off.
  `cos doctor` prints whether each runs and why.
- A test's long-lived servers now end with the test, however it dies (SIGKILL, a tool timeout, a `setUpClass` that raises): before, a killed `make test` left its `restate-server`, `cos durable serve` and the python under `uv run` running with no parent.
  `tests/reaper.py` starts a `sh` that blocks on a pipe only the test holds and owns the process group the test's children join; when the test dies the kernel closes the pipe and the reaper sends the group SIGTERM, then SIGKILL 5 seconds later.
  `tests/durable_harness.py`, `tests/test_serve.py`, `tests/test_watches.py` and `tests/test_queue.py` spawn their servers into that group, and `stop()` still ends them in order first;
  `tests/claim.sh`'s and `tests/cos-start.sh`'s ingress stubs exit when their stdin, a FIFO the test shell holds, closes.
- The chief is the only router of questions: a lead sends every question to it, one that comes up while the human steers it in its pane included, and the chief answers what it can and files only the rest with `ledger ask <lead> --to human --option …`, its pick first.
  Its prompt lists what is the human's (merges, anything destructive or that leaves our systems, visual or UX approval, user-facing copy, product or preference calls, access it lacks) and forbids holding a question only in chat.
  `cos decide` now tells the asker every approve or reject of an ask, a ready PR or a stalled PR in one line (the item, the verdict, the option's text, the reason): the task's lead, or the ledger's chief for a task-less ask.
  A ready or stalled PR's reject now reaches its lead in that same one-line form, naming its queue item, with what to do after it.
  The same `ledger decide` write (its new `--tell NAME --text TEXT`) files that line as an inbox item for the asker, keyed `decision:<id>#<seq>`, which `cos decide` closes once the line reaches the asker's live session or a gone lead's resume.
  An answer that can no longer help (the lead's task ended, its PR merged or closed) closes its item undelivered and says so; a reject of a PR that merged meanwhile no longer exits 1.
  An asker it cannot reach keeps the item, `cos board` shows it, and `cos decide` exits 1.
  `cos decide`, `cos queue --next` and `cos queue --serve` first retry each item an earlier run left open, so a crash between the record and the send delivers on the next run, and a send holds the ledger's `deliver.lock` and goes only while its item is open, so two runs never both send it.
  `cos queue --next` decides the queue one item at a time in the terminal, one keystroke each: `1`-`9` an option, Enter the asker's pick, `a`, `r` (asks its reason), `n`, `s` to skip and `q` to quit.
  `cos board` lists, under needs the human, the open asks for the human and the undelivered answers, each with its count, its oldest item and `cos queue --next`.
  A lead now reads `ledger inbox` when it starts or is resumed, and closes each item it acts on.
- `cos doctor` reports what a lead launch needs, so a broken setup shows there and not at the next `cos start`.
  Every profile must resolve: a user profile that fails, or the one `COS_DEFAULT_PROFILE` names when it fails or does not exist, is a problem, and a packaged one that fails is a plain `unavailable here` line.
  A resolved profile's `skills_on` name with no skill in the lead config's `skills/` gets a plain line.
  `rex-agents` must be on PATH with `launch --help` naming `--settings` and `--append-system-prompt-file`, else a problem says what the lead loses and to update rex-agents.
  Each Claude Code config cos launches into (`CLAUDE_CONFIG_DIR` else `~/.claude`, and `COS_LEAD_CONFIG`) that exists must run `cos claim-hook` on `PostToolUse`, `SessionStart` and `SessionEnd`, else a problem names the events missing.
  A missing `Stop` hook is a plain line, and a problem only when `machine.json`'s `stop_gate` is `block`.
  A gh account whose login gh reports as anything but `success` on a host is a problem naming that host, `gh auth status` and `gh auth login`; before, any such account made `gh auth status` exit 1 and doctor printed `gh accounts: none logged in`.
  Doctor reads `gh auth status --json hosts`, and a gh too old for `--json` keeps the old reading.
  Resolving a Codex profile runs `codex plugin list`, so doctor can take up to 10 s more.
  `cos doctor --alert` checks none of this.
- `cos restart-stale` leaves a session it cannot restart as it found it.
  It types `/restart` before it touches Remote Control, and disconnects Remote Control only when Claude Code refuses `/restart` for it;
  a Claude Code without `/restart` (`Unknown command: /restart`, as a binary outside the native install root says) keeps Remote Control connected and an empty prompt, is reported, and is never tried again on that version.
  A vim prompt in normal mode, which Claude Code draws with no label, gets no key: typed there, `/remote-control` ran as vim commands and left `te-control` in a chief's prompt.
  A failed check after typing erases, with Backspace, a piece of the pass's own text left in the prompt, and never other text.
- The chief sharpens the brief before `cos start` for new work whose shape is open: the practitioner's view, raw material, methods, an outside check, evidence then a `QUESTION:` checkpoint then code, and the user's words quoted; maintenance and small, fully specified changes skip it.
- `cos chief --harness agy` runs the chief of staff on Antigravity CLI (`agy --dangerously-skip-permissions`, as `agx` does) with the chief's terms as its `cos-chief` agent and a `cos-chief` plugin under `<ledger>/agy`, writing nothing under `~/.gemini`.
  Reason's MCP server and hooks come from `reason-network setup` run under a temporary HOME at each launch.
  `cos claim-hook` reads agy's hook payloads: the push subscription, the WAKE gate on `Stop`, the chief's conversation into `chief.json`, and a guard that denies `gh pr merge` and production deploys.
  `cos doorbell`, started beside an agy chief in Rex, types one line into its idle, empty prompt when Reason holds mail for it, since Reason delivers to an agy session only at its next turn; it reuses `cos restart-stale`'s typer, which now takes a readiness check, a prompt marker and vim mode's keys.
  One harness table in `identities.py` now names `claude-code:`, `codex:` and `antigravity:` conversations for `cos start`, `cos close`, `cos watch` and the queue's agent check.
  Experimental: leads stay on Claude Code and Codex, and an agy chief needs rex-agents b89fd4a (#12) or later to own them.
- `cos start --requires <skills>` records the skills a lead must run on its PR diff as the task's `requires=` field, names joined by commas, refused before any change when malformed and with `--recover`.
  The lead terms tell every lead to read that field when it starts and before each `DONE:`, save each skill's report as `.cos/skills/<name>.md`, and give each a `skill <name>` criterion in `.cos/evidence.json`.
- `cos restart-stale` restarts each rex-agents worker that runs a Claude Code other than the installed one, with Claude Code's own `/restart` typed into its prompt once it has been idle 2 minutes: the same process, pane and conversation, on the new binary.
  Remote Control is disconnected first and reconnects under a new link.
  Busy, background-shell and waiting sessions wait; a chief is told once per version, never restarted.
  `cos serve` runs `cos restart-stale --auto` each minute with `COS_AUTO_RESTART=1`; it is off by default.
  A restart keeps the terms the session launched with: new lead terms, profiles and plugin versions still need a relaunch.
- `cos audit <task | transcript.jsonl> <skill>...` reports which of the named skills a lead ran,
  from its Claude Code transcripts on this machine,
  subagents included: per skill each signal seen and its `file:line` (a `Skill` call, a read of its `SKILL.md`, or an `Agent` call to the agent it spawns, `comment-sicko` for `no-comments`),
  else `none`,
  and exits 1 when a named skill has none,
  so a parent can check a lead without trusting its report.
- A profile's `skills_on` list turns each named skill on for its sessions and leads, over an `off` in the user's `skillOverrides` and over the profile's own `skills` list.
  `poteto` lists `how`, `why`, `blast-radius` and `benchmark-checklist`: user skills that wrap the pstack skills of those names, which pstack ships with `disable-model-invocation`.
  Keep the four `off` in `skillOverrides` and only `cos profile poteto` and poteto leads list them.
  A Codex profile refuses the key.
- A PR leaves its owner's poller once every subscriber has been told it merged or closed, not 7 days later at `PR.prune`, and a read of an ended PR removes it again, so the PRs ended before this build leave at their next read.
  A reopened PR is read again when a subscriber pushes to it or runs `cos watch`; a reopen with neither goes unseen.
  A read offers a wake to a subscriber whose offer of that wake went `failed` or unread again only after a backoff that starts at `COS_POLL_HOT_S` (60 s) and doubles up to an hour, kept in the PR's `backoff`;
  meanwhile the next subscriber gets the wake in place of one whose offer failed, one whose offer went unread holds it outside a failover, and a failed pop-up is tried again at each read;
  the subscriber's push, `cos watch`, live session start, delivery or ack, or a new wake key, starts it over.
  The ack-timeout failover, the next subscriber and the pop-up do not wait on it.
- Every resume path,
  `deliver`,
  `cos revive`,
  `cos start --recover` and a queue reject,
  asks one guard,
  `effects.refusal`,
  and `deliver` and a reject ask it again after the worktree refresh: no resume when the task and its rex-agents record name different conversations or the task's is malformed,
  the conversation exited cleanly,
  it runs elsewhere on Reason,
  or the lead's PR is merged or closed,
  the PR found from the lead's pushed branch when its task records none.
  An unreadable PR or Reason answers `unknown`, so a WAKE is offered again rather than handed on.
  `cos serve` runs `cos revive --auto` only with `COS_AUTO_REVIVE=1`: it can close a pane someone just started using and reads GitHub beside the Poller.
- Leads open in the ledger's playground, the Rex session `<ledger>-leads` (`cos-cos-leads` for `cos-cos`), never in the chief's tab.
  Leads share a playground tab as rex-agents' equal grid (`rex-agents launch --with` a lead there) while every pane keeps at least 80x24 cells at the tab's size, read from the sizes a Rex client gave the tab's panes, else another playground tab's; a playground no client has shown takes a tab per lead.
  the next lead opens a new tab of the playground (`--new-session`).
  At 281x71 a tab holds six leads, at 200x55 four.
  After each open cos evens out the tab's borders, since Rex does not rebalance on a close.
  `cos revive`,
  `cos start --recover`,
  `cos decide`'s resume and `cos teammate host`'s `deliver` land a lead back in the playground by the same rule,
  passing `rex-agents resume --with` or `--new-session`: this needs a rex-agents whose `resume` takes those placement flags,
  and with an older one a resume through cos fails before anything runs (`cos revive` keeps the husk).
  A ledger name that is not a valid Rex label, such as `team.alpha`, gets a valid playground label with a digest.
  Removed: placement beside the parent's pane, `leadpane.py --beside`, the six-lead cap, `--tab` for leads, the scratch shell a resume opened beside, the rebalance of the chief's tab, and the task's `parent_pane` field, which `cos start` no longer records (one already on a task is ignored).
  After you install it, a lead already open stays where it is; its next resume through cos moves it to the playground.
- Dead leads come back only when there is work for them.
  `cos serve` runs `cos revive --auto` each minute: it resumes an active lead with no PR, on GitHub too, that died without a clean exit after 3 minutes, only for Claude Code sessions written since it first ran under a config with the SessionEnd hook;
  retries wait 1 then 5 minutes, and a fourth resume within an hour becomes a stop and one pop-up until the lead is seen live or `cos revive` resumes it by hand.
  `cos claim-hook` records a clean `SessionEnd` (any reason but `other`, which a closed or killed pane gives) in `.sessions/ended/<conversation>` and its next `SessionStart` removes it.
  A lead whose PR is merged or closed is never resumed: `cos revive` prints `closed PR: run cos close <task>`, `cos start --recover` refuses, a queue reject leaves an inbox item, and `deliver` answers `failed` (`unknown` while the PR cannot be read).
  `deliver` never resumes a session that exited cleanly, or a ledger lead with no rex-agents record or a done or dropped task; `cos revive` and a queue reject skip a lead that exited cleanly or runs elsewhere.
- `cos chief` enforces one chief per ledger.
  It records the chief's processes (each pid and start time, which exec keeps), conversation (a new chief gets a `--session-id`), Rex pane and directory in `<ledger>/chief.json`, under `<ledger>/chief.json.lock`, and refuses a second chief while one of them runs.
  The refusal names the live chief's conversation (from Claude Code's session record of its pid, so a `/clear` shows), Reason address, Rex session and pane, and its resume lines.
  A chief that exited does not block, and the new start prints `cos chief --resume <id>` to reopen it; `cos chief --resume <id>` of the recorded chief is allowed.
  A `cos chief --resume <id>` of the live chief's current conversation (as Claude Code's session record names it), or a launch past the override, joins its record, and the ledger stays held while any of its processes runs.
  `-p` gets no exemption, and `--bg` and `--background` are refused.
  When `ps` cannot be read it warns and starts, leaving the record; a launch that fails puts the previous record back.
  `cos help chief` names the human's override.
  A chief from cos 0.9.0, which holds `chief.lock` for its life, also refuses a new one.
- The lead terms tell a lead to write multi-step shell to a script file and run it with `bash <file>`, and to pass that rule to its subagents, since Claude Code prompts on a command it cannot parse even under `bypassPermissions` and that prompt stalls an unattended lead.
  The chief prompt sets how the chief answers a lead's permission prompts relayed over Reason with `rex-agents answer`: allow reads, tests and commands confined to the lead's worktree or a scratchpad;
  deny, with a reason the lead can act on, deletes or overwrites outside those and commands it cannot parse;
  and leave merges, deploys, prod changes and anything that leaves our systems to the human.
- `cos improve metrics|mine|sample|score` builds Phase 0's instruments from `docs/recursive-self-improvement.md`: product and overhead typed turns per ISO week,
  merged product changes and guardrails,
  a Sonnet miner that labels each typed turn (and each ledger lesson) once under a budget cap,
  and a 100-turn labeling sample with a precision and recall score.
  It reads this machine's transcripts through `cos cost`'s reader, and writes only under `~/.local/state/cos/improve/`.
- When a lead's PR merges or closes,
  cos closes the lead itself: an ack delay (`COS_ACK_MIN`, 15 minutes) after the lead was told (its end notice delivered, or its session gone),
  `PR.report`'s delayed `Owner.reap` asks the `cos-actions` host on the lead's machine to run `cos close` on the open ledger task whose `pr` is that PR and whose lead is that session,
  so its pane,
  processes and worktree go and the task reads `done` (`dropped` for a closed PR) with no chief live.
  A `cos watch` session leads no task and closes nothing, and a task a chief already closed is left alone; one its lead set done or dropped with its worktree still there goes to the driver, and the lead's terms now forbid setting that state.
  A lead that missed its end notice (a failed send, or gone then and back by the close), or whose rex-agents worker is not that session on this task, is not closed: its driver gets the item instead.
  A lead that got no end notice and so no reap (a PR that ended before this build, a lead subscribed only to a branch whose PR no read saw open, a machine that never answered the notice) is the chief's: `cos board` keeps showing its task `next: close`.
  A Codex lead subscribes with `cos watch <PR url>`, as its terms now say, since the push hook sees Claude Code sessions only.
  A refused close (a dirty worktree, say) leaves the task and asks its driver once per end, `--key auto-close:<task>:<end>`, naming why.
  A close the machine cannot answer goes again an ack delay later, three times in all, then pops up the human.
  The chief's prompt runs `cos close` by hand only after such a refusal; the lead's prompt says cos closes it 15 minutes after its end notice.
  The close request is new to the deliver protocol: a host on an earlier build answers it `failed` (bad request, no `cwd`) and closes nothing, which pops up the human, so update each machine after the orchestrator, as before.
- `cos claim-hook` now subscribes a push on any line of a multi-line Bash command: after a heredoc, a comment or a backslash-newline.
  It read a newline as a space and failed on an apostrophe in a heredoc body, so a session that pushed that way never joined its PR and got no WAKE: 12 of 92 push commands in one week of transcripts, three of them leads' pushes to open PRs.
- A profile's `permission_mode` now sets its lead's Claude Code permission mode, so a profile can trial `auto` on some leads; a lead with no profile, or a profile without the field, still runs `bypassPermissions`.
  `cos start` and `cos start --recover` read it from the profile.
  The task records the mode the worker actually launched with, read from its rex-agents record when cos records the lead's conversation: `permission=<mode>` for any mode but `bypassPermissions`, cleared when a relaunch runs `bypassPermissions`, untouched by a record without the mode.
  `cos retro` reports it as `permission`: `bypassPermissions` for a Claude lead with none, null for a Codex worker or a task with no recorded lead conversation (a task whose only launch failed, or one closed before 2026-11-23, when cos began recording it).
  A mode outside the choices `claude --help` lists for `--permission-mode` (`acceptEdits`, `auto`, `bypassPermissions`, `dontAsk`, `manual`, `plan`) refuses `cos start` before any change,
  `cos profile` before it launches,
  and `--recover` before it refreshes the worktree unless the worker's rex-agents record holds a conversation,
  which is refreshed and resumes with its recorded flags.
  A profile with `permission_mode: default`, which `cos profile` used to pass through, now fails: write `manual`, its name in Claude Code's help.
- The chief's prompt borrows three habits from poteto-mode without running it.
  A brief restates the goal in one line and names the data shape and observable done criteria before any approach.
  Judging a lead's design, question or diff, the chief prefers the option that deletes or reuses over one that adds.
  On `DONE:`, beyond `cos evidence`, the chief checks each claim about behaviour on the artifact: it runs the command, opens the capture or reads the diff at the PR head.
- `cos start` gives a lead started with no `--profile` the profile `COS_DEFAULT_PROFILE` names, so `COS_DEFAULT_PROFILE=poteto` makes poteto leads the default.
  Unset or empty, nothing changes.
  `--profile default` starts one plain lead, with no profile field on the task, and any other `--profile` or `--harness` still wins.
  A value that names no profile refuses the start before any change, with the error an unknown `--profile` gives.
  `--recover`, `cos revive` and a resume keep the task's recorded profile, none included, and never read the variable.
  `cos help` lists the variable.
- `cos doctor` reports a loaded LaunchDaemon that differs from the job `cos install-launchd` last staged in `<state root>/boot/`, ignoring variables staged empty, since launchd treats those as unset.
  That is the state an update leaves when its `install-launchd --refresh` printed admin commands no admin ran: `cos serve` keeps running the old job until then.
- `cos serve` holds an exclusive `flock` on `<state root>/serve.lock`, so a second one on the same machine exits 1 with `cos serve: another cos serve holds <path>` before it starts a listener.
  Before, a `cos serve` started by hand beside the launchd job ran a second host, with its own `teammates` and `cos-actions` listeners, and a second doctor and distill loop; on the orchestrator until its endpoint failed to bind port 19080, and with `--host-only` for good.
  The kernel drops the lock when the process dies, so a crash or a launchd restart leaves nothing stale.
- `cos install-launchd` without `--refresh` no longer stages a daemon that drops a variable the installed one has when the shell lacks it.
  Run from a shell with no `SSH_AUTH_SOCK`, it printed admin commands that would reinstall `com.0xjgv.cos` with no ssh agent, so `cos serve` would lose git over ssh.
  Now a blank in the shell keeps the installed job's value, and a value the shell sets still wins.
- `cos doctor` reports a machine on another `cos` build than the orchestrator, instead of leaving its wakes to fail with no error as #134's did.
  The endpoint serves a stateless `Cos.version` handler that returns the build it runs, `{version, commit}`, and uses no Restate operation or state; it gets one attempt, so a probe while the endpoint is down fails at once instead of retrying and holding the refresh's drain.
  On every other machine `cos doctor` and `cos doctor --alert` compare this install's commit with the one the orchestrator's ingress returns, and a difference is a problem line and a pop-up within 15 minutes.
  On the orchestrator they compare the running endpoint's commit with the installed one, which differ when `cos serve` kept its old code after an update, as under a LaunchDaemon whose file changed until the admin's commands run.
  An endpoint older than the probe, whose ingress answers 404, counts as another build; an ingress or endpoint that does not answer does not, as its own check reports it.
  They compare commits, since every build between two tags reports one version: `scripts/package.sh` already stamped the commit, `<hash>-dirty` from a checkout with uncommitted changes to tracked files.
  A hash that one clone abbreviates longer than the other is the same commit.
  `AGENTS.md` gains the update rules this stack makes true: one reader for stored subscriber entries,
  handlers free to change their Restate operations but delayed-send targets kept for 7 days,
  the orchestrator first with deliver changes the previous host can still answer,
  and launches that name `cos <command>`.
- On the orchestrator, `cos install-launchd --refresh`, which every install and update runs, waits before it restarts `cos serve` until restate-server shows no invocation `running`, `ready`, `suspended` or `backing-off`, at most 2 × `COS_DELIVER_S` (180 s).
  An invocation in flight at the restart replays on the new code, and one whose handler's Restate operations changed meets other commands in its journal and holds its object until killed, as in #133.
  The wait covers the kickstart of an unchanged LaunchAgent, the reload of a changed one and the SIGTERM to an unchanged LaunchDaemon's pid; a changed LaunchDaemon still waits for the admin's commands, which restart `cos serve` with no wait.
  It prints `Waited <n> s for the Restate invocations in flight to finish` when it waited, and nothing when nothing was in flight.
  It names each `paused` invocation on stderr and does not wait for it, since it never drains by itself.
  At the cap it names each invocation still in flight and restarts anyway, and an admin API that does not answer for the whole cap restarts it with no drain.
- `cos durable status` prints, for each rule cos reads an earlier build's stored values through, how many values on this restate-server still need it, as `stale <rule>: <count> (<what the earlier build wrote>: <what it reads as>)`.
  The rules are the three subscriber fields in `ingress.UPGRADES` (owner, person, cwd), subscriber entries the reader drops, the `popped` and `rerequested` marks still kept on a `PR`, and pendings with no `phase`, with no `tried`, or offered to a lead `Owner`.
  A rule whose count is 0 on the orchestrator can be deleted, and the shortcut comments in `cos/durable/` now name the count that clears each one.
  The count reads the `subscribers`, `pending`, `popped` and `rerequested` state of every `PR` and `Branch` in one admin query, and never changes the exit code.
- A stored subscriber entry has one shape, `Subscriber` in `cos/bin/ingress.py`, and one reader, `ingress.subscribers()`, which passes each entry through `ingress.upgrade()`.
  An entry lacking a field reads it with the writer's own value,
  and three fields an earlier build wrote otherwise read through a rule in `ingress.UPGRADES`: a missing or `<ledger>/<task>` owner as the entry's conversation,
  a missing or empty person as its address's machine,
  and a missing or empty cwd as its worktree.
  The person rule is the #137 fallback, moved from `location()`, which now only projects the entry's person, pane and cwd.
  `Branch.prune`, `Poller.tick` and `cos claim-hook`'s session lookup read entries through `ingress.subscribers()` too, so the hook, like the handlers, counts only a conversation's first entry.
  A read rewrites nothing: an upgraded entry is stored at the next write a handler already makes, and no handler's sequence of Restate operations changed.
  A field added to the writer, `objects.subscriber()`, with no matching field in the type, or a field in the type with no default or rule, fails `tests/test_shapes.py`.
- `tests/test_durable_two_machines.py` runs a wake's whole path across two machines in `make test`.
  The orchestrator runs the real `PR` and `Owner` objects on a test `restate-server`, and a second machine runs a real `cos teammate host` with its own state root, `machine.json`, `HOME`, and stub `rex`, `rex-agents`, `claude` and `reason-network`.
  The stub `reason-network` in `tests/durable_harness.py` hands each send to that machine's `cos-actions` session to its host, which delivers there and resolves the reply's awakeable at the test server's ingress.
  Its tests cover a live session delivered, a gone one resumed, an earlier build's entry with no `person`, a merged PR's end notice, and one request handed over twice.
  Each of the first, third and fourth fails when the fix of #134, #137 or #138 is undone.
  The file adds about 5 seconds to `make test`.
- Parallel PRs no longer collide in `README.md`, `AGENTS.md` and `CHANGELOG.md`.
  A PR adds its changelog entry as its own file, `changes/<slug>.md`, instead of editing `CHANGELOG.md`; at release, `sh scripts/changelog.sh X.Y.Z` folds the entries into `## X.Y.Z`, newest first, and `make release` refuses while one is left.
  Each test file's description moved from `AGENTS.md` to the `tests/<stem>.md` beside it.
  `README.md`, `AGENTS.md`, `tests/*.md` and `changes/*.md` hold one sentence per line, a sentence over 300 characters broken again at its semicolons or commas, and `make test` fails on a file that does not (`python3.13 scripts/reflow.py <file>` rewrites it).
  Before, 86 of the last 150 non-merge commits on main touched one of the three files, and `AGENTS.md` was 45 lines and 61 KB with one line of 8,692 characters, so git could not merge two edits to one paragraph.
- `cos ack [--ask] <PR url> <reason>` answers a wake with no push. Run from the session that holds the wake, it calls the new `PR.ack`, which clears the pending wake and keeps `{key, conv, reason, ask, popped, at}` in the PR's `acks` (the last 20). The ack timer then finds nothing pending, so no session goes `no ack` and nobody is popped up; the session stays the owner, and the wake key stays delivered, so the same state does not wake it again while a new one does. `--ask` also pops you up once with the reason as its question and the session's resume line. Only the PR's owner, active on it, with the wake delivered to it, can ack. A late ack counts too: after the ack timer marked the session `no ack` and the wake missed, a `cos ack` from the session it was delivered to makes it active and the owner again, clears `missed`, and keeps its row with `late: true`. Anyone else gets `acked: false`, and `cos ack` exits 1 with a line that names the usual cause: a newer state of the PR replaced the wake. The WAKE packet gains a line before its last: `Nothing to push? Answer with cos ack <url> "<why>"; add --ask to put a question to your human.` Before, a push was the only answer `PR` heard: a session that read the PR and found nothing to do (15 of the 35 such wakes replayed from one week) or waited on you was marked `no ack` after `COS_ACK_MIN`, and you got a pop-up to reopen a session that was still open.
- A session that stops while it holds a wake it has not answered is recorded, and can be refused the stop. `cos claim-hook` is also a `Stop` hook (the README has the settings): it asks the session's `Owner` once (`Owner.stop`, within 1.5 s of the hook's start) which delivered wakes the session still owes, with no push or `cos ack` since the offer, and appends one row per owed wake to `<state root>/.sessions/stops.jsonl`. With `cos machine --write --stop-gate block` on the orchestrator (`machine.json`'s new `stop_gate`), it refuses the stop once per wake key with a two-line reason that names the PR and its flags and says to push once, `cos ack`, or stop again if the wake was handled on GitHub. Off by default: `off`, or no value, only records. `Owner.stop` reads `machine.json` at each stop that owes a wake, so a change needs no restart. Before, such a session was found only by the ack timer, `COS_ACK_MIN` later, which then had nobody to fail over to.
- `cos cost [--since <YYYY-MM-DD>] [--json]` reports what each PR cost in tokens and in your touches, read-only, from this machine's Claude Code transcripts. It charges each API call once to the PR of the worktree and branch it ran in, from the call's own `cwd` and `gitBranch`: a ledger task's worktree on its branch, the default branch or none, a `PR` subscriber's worktree on the PR's branch, else the PR GitHub names for that repository and branch (for a call recorded on the default branch or none in a `.worktrees/` worktree, the worktree's own branch). A call goes to the first of those PRs opened that had not ended when it ran, else to the last that ended within a day before it. Prompts and WAKE receipts count once across forked transcripts. A repository or PR GitHub says does not exist is an answer with no PR; a failed read is one stderr line, exit 1, and an `incomplete:` line at the end of the text report. Per PR it gives tokens before and after the PR opened and inside wake windows, in units, human and peer prompts, your decisions, WAKE receipts, Stop-hook nudges, and acks; then the median and p90 per merged PR, the units on PRs closed unmerged, a cohort line that accounts for every call read, and the five places with the most units on no PR's branch. Before, cos reported neither tokens nor human touches per PR, so no change could be judged against them.
- `cos doctor` reports a problem when the shell's Claude Code config (`$CLAUDE_CONFIG_DIR/.claude.json`, else `~/.claude.json`) has no `reason-network` MCP server. A session started from that config never gets a Reason address, so `cos durable serve` marks it `gone` and parks its WAKE in `missed`. On 2026-11-27 every open watched PR's subscriber was `gone` this way: sessions ran under `CLAUDE_CONFIG_DIR=~/.claude-work`, which `reason-network setup` had never wired (measured).
- The `Poller` no longer spends an owner's GitHub quota on branches. A pushed branch's read asks only for its open PRs' heads (state, number, URL, branch, sha, head repository), which is all `Branch.promote` needs, and a branch keeps its owner at `COS_POLL_HOT_S` only for 30 minutes after its last push; then the owner goes back to `COS_POLL_S`, so a PR opened later is found within that delay. Before, each branch read ten PRs at the full fragment (21 points against a PR's 2), and one branch nobody opened a PR for kept every PR of its owner read each minute until `Branch.prune`, a week on: five such branches and seven PRs cost 119 points a minute, past GitHub's 5,000 an hour.
- No exclusive chief. The chief of staff is any session that delegates, and a lead's parent is the session that ran its `cos start`. `cos start` records the caller on the task as `owner` (its conversation, as before), `parent` (its Reason address, from `reason-network who`) and `parent_pane` (its `REX_BLOCK`); a rerun or a `--recover` relaunch from another session records that session instead, and a rerun rewrites the terms file with its address. The lead terms' `CHIEF` is the parent's address. A session with no Reason address gets `none` there and one stderr line, and `cos start` no longer refuses it. A lead opens beside `parent_pane` (`leadpane.py --beside`) while Rex runs a program other than a bare shell there, else in a tab of the Rex session `<ledger>-leads`. The tab fit, the six-lead cap and the rebalance are unchanged, and `cos revive`, `cos start --recover`'s resume, `cos decide`'s reject and `cos teammate host`'s `deliver` pass the task's `parent_pane`. `cos chief` is a thin launch: Claude with `cos.md`, `LEDGER_DIR` (default `~/.local/state/cos/cos-<repo dir>`), `LEDGER_AS=driver` and `COS_ROLE=chief`, and any number of sessions may run it on one ledger. A lead talks to "your parent", still leaves each message in `ledger ask - … --to driver` before it sends, and, when the parent is gone (its address is `none`, or the send fails or is queued offline), also sends it to you with `notify: true`. No lookup runs before a send, so a parent that restarts with a new Reason address reads its leads' messages in `ledger inbox`. Removed: `cos chief-address` and `cos/bin/chiefaddr.py`, `chief-address.json`, `chief.lock` and its lease (`cos/bin/leases.py`), the refusal of a second chief, the chief's SessionStart hook, `COS_CHIEF_TOKEN` (no longer set, and no longer an agent marker for `cos decide`, the queue page or `ledger decide`), `cos revive`'s `cos chief --resume` lines, `cos doctor`'s chief line, and `cos directory`'s chief section and `chief` target. After you install it, a lead started before this release keeps the `CHIEF` the old `cos start` wrote, and its task has no `parent_pane`, so `cos revive` and the resumes open it in `<ledger>-leads`. Its terms still run `cos chief-address` before each send, which now prints the command index and exits 2. That failure does not report the chief offline, so the lead sends to its `CHIEF`, and to you with `notify: true` when that send fails or is queued offline; the message is in `ledger inbox` either way. A chief launched before this release keeps the old `cos.md` and its SessionStart hook, which runs the removed `chiefaddr.py` and fails at the next resume, `/clear` or compaction. `cos chief --resume <id>` relaunches it without both, and Reason may give it an address its older leads do not know. Leftover `chief.lock` and `chief-address.json` files are no longer read. Before, one chief held a ledger's `chief.lock`, a second `cos chief` was refused, `cos start` refused a session with no Reason address, and leads opened beside the chief that held the lease and looked up its address before each send.
- One launchd job per machine, plus restate-server on the orchestrator. `cos serve` (`cos/serve.py`) runs cos's long-running work as threads of one process: on the orchestrator (the machine whose own Reason person `machine.json` names as `orchestrator`) the Restate endpoint, `cos teammate host`, `cos doctor --alert` at start and every 15 minutes, and `cos distill` on Saturday and Sunday from 10:00, once a day (`<state root>/.distill-ran`); with `--host-only`, on every other machine, the host and the doctor. When any part stops it exits 1 and launchd's `KeepAlive` starts it again. `cos install-launchd` installs `com.0xjgv.cos` (and `com.0xjgv.restate-server` on the orchestrator) and retires `com.0xjgv.distill`, `cos-durable`, `cos-doctor` and `cos-teammates` with the heartbeat job; a `--refresh` on a laptop that ran the old jobs removes them and installs `com.0xjgv.cos --host-only`, so the mini's sessions get a host and the laptop stops reporting the mini's jobs. On a machine with no screen login (no `gui/<uid>`, as on the mini) it writes LaunchDaemons that run as you to `<state root>/boot/` and prints the admin's one-time commands; after that, `--refresh` restarts `cos serve` by SIGTERM to its pid, with no `sudo`, while the daemon file is unchanged. `cos doctor` checks Restate, the endpoint and the restate-server job only on the orchestrator. Its log is `~/.local/state/cos/cos-launchd.log`.
- `machine.json` gains `notify`, the Reason person that gets your pop-ups (missed wakes, ready to merge, failed re-requests, `cos doctor --alert`), set with `cos machine --write --notify <person>`; with none they go to this machine's own person, as before. On the headless mini, name the laptop's.

- Wakes are delivered on the owner's machine. A candidate's `Owner` no longer looks up the session's Reason address, which Reason resolves only on the session's own machine: it makes a Restate awakeable, sends `deliver` (`{id, conv, pane, cwd, packet, resume: true, reply: <the awakeable's id>}`, a new `id` and awakeable per attempt) to `<person>/cos-actions`, the `cos teammate host` of the session's machine, and waits up to `COS_DELIVER_S` seconds (90) for the host to resolve the awakeable with its reply at the orchestrator's ingress (`POST /restate/awakeables/<id>/resolve`). `delivered` and `resumed` make the session the owner, as a send did; `failed` marks it `offline` (`deliver failed`, which a later walk revisits) and offers the wake to the next candidate; `unknown`, no reply, or a reply to another `id` holds the wake for the next read, which offers it again with a new `id`. The reply completes the awakeable in the invocation's journal, and the `Owner` keeps the last one as `prs[<pr>].delivery`. A session on the mini goes the same way, to the mini's own `cos-actions`. To say where a session runs, `cos claim-hook`'s push, its `SessionStart` (`resume`) hook and `cos watch` record `person` (the machine's Reason person, from `machine.json`, else `reason-network who`), `pane` (`REX_BLOCK`) and `cwd` (the session's real one) on the PR entry; the resume hook now calls `PR.session` on each PR where the session is active as well as offline, so a session resumed in a new pane gets its next wake there. An entry an earlier build wrote names no machine and is delivered through the mini's own host, with its worktree as its cwd. `cos machine --write` records `person`, and `cos doctor` (and `--alert`) reports a `machine.json` that names no orchestrator and a machine where no `reason-network listen --as cos-actions` runs. The end notice and `cos decide`'s reject are still a plain Reason send from the mini. Set up each machine with `cos machine --write --orchestrator <the mini's Reason person>` before delivery works there.
- Leads are sessions, and `cos durable serve` no longer supervises them. The `Ledger` object (`cos/durable/ledger.py`) and the lead path of `Owner` (its `<ledger>/<task>` key) are gone, so `cos durable serve` serves `PR`, `Branch`, `Poller` and `Owner` alone, and its forced register drops the old `Ledger` service. A lead's push subscribes its conversation like any session's (`cos claim-hook` no longer sends `lead`), and its PR wakes it through the session chain: the settle rule, one `Owner.offer` at a time with failover, `round <k>` from the second CI round (it no longer says the chief was told), reviewer re-requests and one end line. A lead now has a session's ack timer. A wake it does not answer within `COS_ACK_MIN` (15 minutes), by a push or a cleared flag, goes to the next subscriber, which keeps the PR's wakes until the lead runs `cos watch <url> --take`; with none, the human gets the missed pop-up. Nothing resumes a gone lead, chases a quiet one, sends `ledger remind` reminders, releases a `wait_for`, sets a lead's Reason status, holds its ready PR until `cos evidence` passes, asks it for lessons, pops up a stalled PR, closes it on merge, fast-forwards the root or raises an alert for the chief. The chief runs `cos revive`, `cos evidence` and `cos close` by hand. `PR.bind` and `PR.unbind`, pinned lead entries, the `deferred` report, the lead form of `PR.session` and the state-only reads (`Poller.add` with `full: false`) are gone. Nothing writes `wakes.jsonl` now, since `Ledger.log` was its only writer, so `cos retro`'s `wakes[]` and `cos distill`'s `actions.jsonl` get no new rows. `cos start` and `cos chief` send nothing to Restate (`ingress.py ledger-start` is gone). `cos board` reads each PR from `PR.last` and the panes from Rex, with no wake, CI round, evidence, re-request or alert mark, and exits 1 when Rex fails. `cos queue` drops the `alert` kind and the evidence hold, so a ledger task's ready PR waits only on its `after` field, with no review or unproven lines. `cos pr` reads no Restate. `cos watches` shows no lead entries and refreshes every `COS_POLL_S`. `cos doctor` drops the Ledger-tick check. `COS_LEDGER_S`, `COS_SILENT_MIN`, `COS_HUMAN_WAIT_MIN` and `COS_WAKE_STALE_MIN` are gone. An earlier build's state reads on: a lead entry is read as its conversation's session entry, a ledger's binding with no conversation is dropped, and an offer pending to an old lead key is made again. Before, a lead's PR had a second wake path, pinned ahead of every session and with no ack timer, and cos sent leads and the chief many messages besides the work a PR needed.
- `cos teammate host` gains a second Reason session, `cos-actions`, with one action, `deliver`, so the orchestrator on the mini can reach a session on this machine: Reason resolves a conversation's address only on the session's own machine, and `rex-agents --server` refuses a cwd it cannot see, so neither works from the mini. The request is `{id, conv, pane, cwd, packet, resume, reply}`; the reply, `{id, result: delivered|resumed|failed|unknown, why}`, resolves the awakeable `reply` names through `COS_RESTATE_INGRESS` (a failed resolve is one log line), and a request with no `reply` is `failed` with nothing done. The host reads liveness from local Rex (the pane found through `rex session inspect`, then its process and status records) and local Reason: a pane running a program gets the packet over Reason; no pane, or a bare shell, with no live Reason session is resumed with it when `resume` is true, a lead with a rex-agents record by `rex-agents resume` as its ledger task's owner (placed by leadpane), any other Claude Code session by `claude --resume <id> -- <packet>` in a new tab of the Rex session `cos-sessions`, left running; a live Reason session with no pane here is `failed`; a failed Rex or Reason read is `unknown` and does nothing. A rex-agents record no open ledger task names is `failed`, never resumed plain, which would drop its terms and permission mode. Only the Reason person `machine.json` names as `orchestrator` is served (`cos machine --write --orchestrator <person>`, the salvaged `cos/bin/machine.py` from #122); any other sender costs one log line and gets no reply, and no argv comes from the wire. A repeated `id` acts once and resolves the repeat's awakeable with its reply from `<state root>/deliveries.json` (kept 7 days); an id whose first attempt was cut short replies `unknown`. deliver runs in its own thread, so a minutes-long teammate answer never holds it up. The host's job (`com.0xjgv.cos`) carries `REX_SERVER` and `COS_RESTATE_INGRESS` beside `PATH`, since launchd reads no `~/.zshenv`: on a machine other than the orchestrator, run `cos install-launchd` from a shell whose `COS_RESTATE_INGRESS` names the orchestrator's ingress (`--refresh` keeps the job's own). Nothing on the mini sends `deliver` yet.
- `cos doctor` and `cos doctor --alert` report interactive Claude Code and Codex sessions running on this machine that `reason-network who` does not list here: `PROBLEM agent sessions here missing from Reason Network (<n> claude-code running, <m> on Reason): ...`, naming the fix (`/mcp` and reconnect `reason-network`, or restart the session; `reason-network doctor`). A failed `who` read is its own line. `claude -p`/`--print` (teammate asks, distill), `claude mcp`, `codex exec`, `codex app-server` and processes with no terminal are not counted. Before, on the mini, four sessions had lost their `reason-network` MCP child, and their WAKEs went `missed` with nothing saying why.
- Leads join the wake chain, the last step of [one-owner.md](docs/one-owner.md). `PR`'s `leads` map is folded into its subscriber list: a lead's entry (`owner: <ledger>/<task>`, its `conv` the conversation that last pushed, null for a lead its ledger bound before any push, `via: ledger` or `push`) is pinned at the front, in bind order, so `cos watch --take` cannot move a session ahead of it and `cos unwatch` never declines it. One entry per agent: a lead's push makes only its lead entry, and `PR.unbind` turns a push-made entry its task never confirmed into its conversation's session entry and drops a confirmed one, handing on a wake it held. `PR` offers a lead its wake like any candidate (`Owner.offer`): a live lead's `Owner` sends it and reports `delivered`, or `failed` with `send failed`; a gone lead's holds it (`deferred`) until the next `Owner.check` resumes it with the packet, reporting `delivered`, or `failed` with `resume failed` (both with `no-worker:`). On `failed` the wake goes to the next candidate, so a session that pushed to a lead's branch or ran `cos watch` now gets the lead's wake when the lead's send or resume fails or its session ends (`SessionEnd`, matched by the conversation the lead entry holds), with `Next if you don't answer: none.`; the lead takes the next wake once back. A lead keeps an unanswered wake and raises `unresolved:` as before; it has no ack timer. Nobody left sets `missed` with no human pop-up for an offline lead; a lead resumed while its PR holds `missed` carries it in its resume text (`PR.session {owner, live, delivered, key}`), and one found live again with no resume is offered it over Reason (`PR.session {owner, live}`). Two leads from two ledgers on one PR: the first gets the wake and the re-requests, ready and stalled notices (`duty`), both get every read. The wake key drops its `@<task owner>` suffix, so a changed `owner` field no longer re-wakes the same state. `cos watch` names the first candidate in walk order, a lead included, and `cos watches` marks a subscriber woken only when the walk reaches it. Two O4 races fixed: a `cos watch --take` while another session's offer waits on its report offers the wake again under a new `gen`, so the late report changes nothing; and a PR that reopens while its end notice is in flight clears the end's bookkeeping, and each end report names the end it answers, so a late one no longer marks the open PR ended. Rollback after install: `PR.unbind` each lead entry first (one-owner.md section 8).
- `PR` offers each session's wake to that session's `Owner`, the fourth step of [one-owner.md](docs/one-owner.md). A session's `Owner` is keyed by its conversation (`claude-code:<id>`, `codex:<id>`) and holds every PR it subscribed to in `prs[<pr>]`: the offer in flight, the wake, the CI round, re-requests and ready pop-ups. `PR` alone picks who is next: it sends `Owner.offer` to one candidate at a time (the owner while active, then list order, an entry `offline` for `gone`, `send failed` or `session ended` included), and the `Owner` reports `delivered`, `failed` with its reason, or `unread` (`PR.report`). A failure marks the entry offline and the next candidate gets the offer; nobody left sets `missed` and pops up the human once per head, as before. A report counts only for the pending offer (`key`, `gen`, `owner`, `phase: offered`). The ack timer, SessionEnd's hand-off, a push or `--take` taking a missed wake, and a SessionStart resume (now also recorded in the resumed session's `Owner`) keep their rules. Changes: an offline entry is looked up when a walk reaches it, not before every wake, so `cos watches` shows it offline until then; a wake's hand-off after a failed send, a missing address or a session end lands one report later; while a failover's Reason read fails, `pending` names the candidate being tried, with `phase: retry`. Each session packet carries `round <k>` from the second CI round on the same checks. The ready pop-up and the re-requests come from the PR's duty `Owner` (its owner while active, else the first active entry, else the first not declined), which gets each read; the end notice from each entry's `Owner`, which answers `PR.report {end: true}` (`telling` holds those not answered yet). `PR.prune` sends `Owner.retire {pr}` to each entry. Subscriber entries gain `owner` (a session's equals its `conv`); entries and a `pending` written by an earlier build read as before (`entries()`, a missing `phase` as `delivered`, a scheduled ack timer still matching), and the PR's old `popped` and `rerequested` marks go to the duty `Owner` with the next read. `cos watches` links each subscriber's `Owner` object and its last wake on the PR. A lead's PR keeps its `leads` path unchanged.
- `PR` settles every read, a lead's PR included, the third step of [one-owner.md](docs/one-owner.md). `PR.observe` runs the settle rule once per PR and sends each bound `Owner` the read with `due`, which the `Owner` keeps as `prs[<pr>].offer`; a lead is woken, or resumed with its packet, only for an offered key. The `Owner`'s own settle and its `Poller.hurry` are gone: `PR` hurries the poller for a lead's PR too. A key once due stays due until the flags clear or the key changes, so the read after a failed delivery is due at once, for a session as for a lead. Before, a session's settle was cleared when the key came due, so a failed delivery waited for another confirming read. A lead whose delivery failed now starts a new key's 10-minute cap over, where its own settle kept the first key's clock.
- An `Owner` keeps its marks per PR, the second step of [one-owner.md](docs/one-owner.md). Its `prs` state maps each PR URL to that PR's read (`s`, `cycle`, `acted`), wake, settle, CI round, evidence run, ready and stalled notices, re-requests and end, in place of `of` and the flat `pr`, `pr_cycle`, `acted`, `wake`, `settle`, `ci`, `evidence`, `ready`, `stalled`, `rerequested` and `end` keys. A lead acts only on its task's PR's entry, and its first read of a new PR drops every other entry, so a task that moves to another PR starts its marks over, as before. `cos board`, `cos queue` and `cos pr` read `prs[<url>]` (`prstate.owner_marks`). Behavior is unchanged. An `Owner` written by an earlier build keeps its flat keys unread, so its lead can get one WAKE again for a state it already heard; no installed machine holds `Owner` state yet.
- The Restate `Lead` object is now `Owner` (`cos/durable/owner.py`, still keyed `<ledger>/<task>`), the first step of [one-owner.md](docs/one-owner.md); its observe key is `oobserve:` and the repo-login helper `owner_of` is `login_of`. `cos board`, `cos pr`, `cos queue` and `cos doctor` read `Owner`. "Lead" stays the word for a ledger task's agent. `cos durable serve`'s forced register drops the old `Lead` service: restate-server 1.8.1 takes the update, and a call to `Lead` gets a 404 after it.
- `cos doctor`'s restart hint for a stopped `cos durable serve` also names the LaunchDaemon form, `sudo launchctl kickstart -k system/com.0xjgv.cos-durable`. Before, on the mini, where the durable job is a LaunchDaemon, it named only `gui/<uid>`, which has no such job there.
- `cos doctor` counts a job an admin installed as a LaunchDaemon (`system/<label>`) as loaded, shown `loaded (system)`, and names a retired heartbeat LaunchDaemon's removal (`sudo launchctl bootout system/com.0xjgv.cos-heartbeat`, then remove its plist). Before, on a machine that runs cos with no screen login, such as the mini, where every cos job is a LaunchDaemon with `UserName`, doctor reported each job `not loaded` and missed the heartbeat daemon left behind.
- The heartbeat retires: `cos durable serve` is the one poller. Restate's `Poller` reads every PR cos cares about, and each ledger's `Ledger` tick and each task's `Lead` do for a lead what the heartbeat's cycle did: wakes, resumes, chases, reminders, re-requests, the evidence gate and ready notice, the end of its PR and the alerts to the chief. `cos heartbeat`, `cos pace`, `cos/bin/heartbeat.py`, `cos-heartbeat`, `cos-heartbeat-owner.py`, `pace.py`, `COS_HEARTBEAT_INTERVAL` and the `com.0xjgv.cos-heartbeat` launchd job are gone, and nothing reads or writes `pr-state.json`, `heartbeat-sent.json`, `heartbeat-pace.json` or `directory-prs.json` (they stay on disk as history). `cos install-launchd`, and the `--refresh` every install runs, installs the distill, restate-server, durable and doctor jobs and boots out and removes any other job file that runs this cos, the heartbeat job among them; the durable job now carries `REX_SERVER` beside `PATH`, since a `Lead` runs `rex` and `rex-agents`, and `--refresh` takes both from the doctor job, then the durable job. `cos doctor` no longer reports heartbeat leases or loops, and reports a still-loaded heartbeat job as a problem (run `cos install-launchd --refresh`). Messages from cos begin `cos:` and `cos <ledger>:` instead of `cos-heartbeat:` and `cos-heartbeat <ledger>:`; inbox items from cos are still `from: heartbeat`. `cos decide`'s reject reaches a lead as before, from `cos/bin/review_queue.py`. The chief loses `cos pace`: a GitHub read runs every minute only while a PR is hot, and a Ledger tick reads only local state, so there is nothing left to slow. Before, two pollers read the same PRs, and the heartbeat's files were a second record of what Restate held. Rollback: `cos update <previous tag>`, then `cos install-launchd`, which reinstalls the heartbeat job; the `--refresh` that `cos update` runs does not, since it reloads only jobs whose file is still there.
- A new launchd job, `com.0xjgv.cos-doctor`, runs `cos doctor --alert` at login and every 15 minutes, and pops you up when Restate stops supervising: the admin API does not answer, the registered `cos durable serve` does not answer its `/health` (or no deployment serves `PR`), a ledger with open tasks has no `Ledger` tick or its tick was due more than 3 ticks (`COS_LEDGER_S`) ago, or an invocation is `paused`. It reads only the Restate admin API, the endpoint's `/health` and the ledgers' logs, never GitHub, and sends one `reason-network send --notify` per problem. `.doctor-alerted.json` in the state root keeps what it sent: a problem that persists pops up once, one that clears and comes back pops up again, and a failed pop-up is sent again on the next run. Plain `cos doctor` reports the same checks and that the new job is loaded. `cos update` refreshes only the jobs a machine already has, so run `cos install-launchd` once to add this one. Before, nothing watched Restate: a paused invocation or a stopped `cos durable serve` went unnoticed until someone ran `cos doctor`.
- `cos board`, `cos queue`, `cos pr`, `cos watches` and `cos directory` read Restate, not the heartbeat's files. One admin SQL query gives each PR as its `PR` object last read it (`last`), each lead's pane, wake, CI round, evidence run and re-requests from its `Lead`, and the alerts its `Ledger` asked; the new `cos/bin/board.py` turns them into the board, whose groups and lines are unchanged. Its first line now gives the oldest PR read and the oldest pane read instead of the snapshot's age, a PR not yet read shows `(not read yet)`, and the `paced:` line is gone, since Restate is not paced. `cos board` makes no GitHub or Rex call and writes nothing; when Restate does not answer it prints one line and exits 1. `cos board --live` reads the open tasks' PRs from GitHub and the panes from Rex, still writes nothing, and with Restate down prints the board without its wake marks and exits 1. `cos board` without `LEDGER_DIR` and without `--all` is refused, and so is an unknown option, where the heartbeat's board ignored both. `cos queue` holds a ready PR until its `Lead`'s `cos evidence` run passed at the head, and with Restate down lists the prompts, asks and alerts alone and exits 1. `cos pr` takes the last wake from the task's `Lead` (with Restate down it prints the PR, one line, and exits 1). `cos watches` shows each PR's state from its `PR` object, a PR only subscribers watch included, and no longer flags a subscriber of a PR a lead is bound to, since it is not woken. `cos directory` shows each PR's state from its `PR` object's last read, `unavailable` while Restate does not answer. A `Lead`'s marks for a PR its task no longer leads are not shown. The heartbeat still writes `pr-state.json`, `heartbeat-sent.json` and `directory-prs.json`, and `cos heartbeat --board` still reads them, until the heartbeat retires. Before, every reader took the heartbeat's files, which Restate's objects do not write.
- Restate supervises each lead on its ledger's tick. `Ledger.tick` reads `rex-agents status --all` once and hands each open task's `Lead` the panes named for its lead (`Lead.check`); the `Lead` reads its own pane and does what the heartbeat's cycle did for it each cycle: `waiting:` for a pane blocked on a prompt (kept through a failed read), `owner:` for a pane another conversation runs or no owner field, the lead's Reason status set as its own conversation, its identity recorded, a gone lead resumed once as the task's owner (with its settled WAKE as the packet, logged via `resume`, or the resume text, and the reminders now due), `no-worker:` when that fails or it stays gone, due reminders sent once to a live lead, a done dependency released (`ledger set --if`, the lead woken or resumed, parked again when that fails, left alone when it changed its wait first; logged via `release`), `dependency:` for a missing, dropped or cyclic wait, and the silent chase (`silent:` after three ignored ticks; a working pane not chased until `COS_HUNG_MIN`). A wake is sent only to a lead whose pane its owner runs. The tick then delivers the alerts its `Lead`s report and its own as the heartbeat did: each asked once as a driver item, rung once to the live chief or as the human's pop-up, answered `cleared` when it goes; `human-wait:` reminds the human, a lead's driver item that waited an hour is told once, `bad-data:` skips a malformed task, and `vanished:` holds every resume when over half the leads leave Rex at once. `Lead` sets its own abort timeout (30 minutes), since restate-server aborts and reruns an attempt silent past its inactivity plus abort timeouts (1 + 10 minutes by default in 1.8.1). The heartbeat's helpers these share (`gone_together`, `due_reminders`, the resume, release and status calls, the hints) move to `cos/bin/effects.py`; the heartbeat runs as before. Nothing is installed until the heartbeat retires.
- Restate acts on a lead's PR reads. A new `Lead` object per ledger task (`cos/durable/lead.py`, key `<ledger>/<task>`) gets each read of its bound PR from `PR.observe` (`Lead.observe`, keyed `lobserve:<lead>:<cycle>:<pr>`) and does with it what the heartbeat's cycle does for that lead: one WAKE per key to the live lead after the settle rule, the include refresh before it, CI rounds, reviewer re-requests, the evidence gate and ready notice (pop-up, `ledger say ready:`, the chief told), the lessons ask, the stalled notice, `unresolved:` from a durable `Lead.stale` timer, and the end of its PR (the lead told, the root fast-forwarded, the `ended:` item, the chief rung or the human's pop-up, `cos close`). It acts once `Ledger.tick` has handed it its task row (`Lead.check`, sent to each open task every tick); a read before that waits for the first check, and a task that leaves the board is retired. `Ledger.log` is now the one writer of a ledger's `wakes.jsonl` (the same v1 `wake` and `outcome` lines, a wake and the outcome it closes in one call), and each tick prunes it, an idle ledger's included. `Ledger.report` keeps each `Lead`'s alerts for the tick that will deliver them. A PR that ends while a lead is bound now records its end and tells no subscriber, then or after the unbind, and its prune keeps a bound PR until the last lead's unbind schedules it again. The heartbeat's helpers these share (the wake and outcome records, `ci_round`, `ask`, `lessons`, `chief_address`, the wakes log's append and prune, `human_merged`) move to `cos/bin/effects.py`; the heartbeat runs as before.
- Restate binds each lead to its PR, and the `Poller` no longer reads every ledger board. A new `Ledger` object per ledger directory (`cos/durable/ledger.py`) ticks every `COS_LEDGER_S` seconds (330) on a durable timer that schedules its next tick first. Each tick reads `ledger board --all` and binds each open task's PR to `<ledger>/<task>` (`PR.bind`, which adds the PR to its owner's poller), unbinds it when the task ends, is dropped or moves to another PR (`PR.unbind`), and hands each PR the ledger ever recorded to the poller as a lifecycle key: `Poller.add` with `full: false` reads only its state, into the PR's new `last`, until it merges. `cos durable serve` sends `Ledger.start` to each ledger directory under the state root when it starts, and `cos chief` and `cos start` send it too (keyed `start:<ledger>:<nonce>`; a failed send is one stderr line). `Ledger.stop` cancels the scheduled tick. `cos claim-hook` adds `lead: {ledger, task}` to a push made with `LEDGER_DIR` and `LEDGER_AS` set (not the chief's `driver`), so a lead's PR binds when its branch is promoted (`via: push`); the ledger's next tick confirms that binding or unbinds it. While a lead is bound, `PR.observe` records the read in `last` and wakes no subscriber: no failover, ready pop-up, re-request or end notice, as for a tracked PR before. `poller.tracked()` and the `tracked` flag are gone (an old `tracked` key is ignored), and a lead's PR with checks running is read at the hot delay like any other. The heartbeat still wakes, resumes and closes every lead. Before, each poll ran `ledger board` for every ledger only to learn which PRs to leave alone, and a failed board read silenced every subscriber. Tested against restate-server 1.8.1: a cancelled scheduled tick never runs, and a paused exclusive invocation holds its key, so the next one on that key waits until it is killed.
- `ledger` refuses a log holding an event that is not v3, naming its line and seq (`corrupt_log`), and no longer folds v2 events. The ledger has written only v3 events since it became a plain tracker (9a2d284), and the 7 ledgers on the old machine held no other kind (measured 2026-11-26), so the v2 folding was dead code.
- The `SessionEnd` hook's 0.8 s for restate-server now counts from the hook's start, before its imports. Before, the clock started after them. With 40 busy CPU loops and 8 copies of `tests/claim.sh` running, the hook took 0.5-1 s to send its first request, and against a hanging restate-server it ran 1.4-1.8 s in all, past Claude Code's 1.5 s limit. Under the same load it now runs 0.9-1.1 s. Under about twice that load, its imports alone can still take it past 1.3 s.
- Leads open as panes in the chief's tab. `cos start` launches a lead beside the live chief's pane (the `REX_BLOCK` `cos chief` records in `chief.lock`) instead of in a tab of a `cos-<ledger>` session, and `cos start --recover`, the heartbeat's resume and `cos revive` aim `rex-agents resume` at the same pane with `--session` and `--block`, so a resume run by launchd outside Rex lands beside the chief, and a restarted chief's new pane takes over. rex-agents lays the tab out: the chief keeps 2/3 of the width for one to three leads and half from four, the leads in balanced columns of up to three; on a 281x71 tab a lead pane is 94 columns wide up to three leads and 69 up to six. After each open cos rebalances the leads' columns, so an earlier close leaves no uneven cell. A launch opens in its own tab of the chief's session when the tab already holds six of the chief's leads, any other pane (another chief, another conversation's lead, your shell), or panes left of the chief. With no chief pane in Rex, each lead opens in its own tab of the Rex session `<ledger>-leads`, and a resume that does not fit the chief's tab (an earlier chief's lead) takes a new tab there. `cos start --session` is gone. The `no-worker` and `vanished` hints now name `cos start --recover` and `cos revive`, since a bare `rex-agents resume` cannot place such a lead. Before, every lead got a tab in a separate session. Known limit: a lead resumes where it launched, since rex-agents' resume has no placement override, so leads started before this, and a lead cos started with no live chief (`--new-session`) or past six (`--tab`), keep that placement when they resume.
- A poteto lead's subagents follow your `~/.claude/rules/pstack-models.md`. The packaged `poteto` profile no longer sets them: its **Models.** line (every subagent on `opus` at `medium`, never `xhigh`) and the matching claim in its description are gone. Before, a lead read both that line and the rule, which disagreed. The lead itself still runs `claude:opus:medium`.
- The install links the `teammates` skill. The skill moves to `cos/skills/teammates/` and ships in the wheel, and `install.sh` (so `make install` and `cos update`) links it to `${CLAUDE_CONFIG_DIR:-~/.claude}/skills/teammates`, and into `$COS_LEAD_CONFIG`'s when set, when nothing is there or a link into a cos install or a dangling one is (a link made by hand to a checkout's old `skills/teammates` dangles now and is replaced), leaving your own directory or link alone; a failed link is a warning. `cos update` from 0.9.0 runs the old installer, so run `cos update` once more to link it. Re-point a `~/.codex/skills/teammates` link at the installed copy yourself. Before, it shipped nowhere and was linked only by hand, so no lead could load the skill its profile kept on.
- The lead terms name the agent-browser guide a lead can load: the `agent-browser-core` or `agent-browser` skill, whichever its list has, else `agent-browser skills get core`. Before, they named an `agent-browser` skill, which a lead on a machine with only `agent-browser-core` never had.
- A PR watched through Restate (a push or `cos watch`) re-requests its reviewers, as a ledger task's PR does. `PR.observe` re-requests each reviewer `prstate.derive` lists (latest review commented or requested changes on an older head, not approved, every thread they opened resolved, no request pending for them by name) in one GitHub call, once per (sha, reviewer), kept in the PR's `rerequested` state; a call that still fails after the step's retries costs one pop-up for you per (sha, reviewers) and is not tried again at that head. A ledger-tracked PR is left to the heartbeat. Before, only the heartbeat re-requested, so on Corgea/cli#212 the session fixed and resolved `leenk7991`'s thread and nobody asked them to look again.
- A heartbeat stopped while it saved a file now stops. The stop's `SystemExit` could land just after the rename, and the cleanup's failed unlink of the renamed temp file replaced it with a `FileNotFoundError`, which the heartbeat caught and logged as `cannot write`. The loop then ran on, held the ledger's lease, and the next heartbeat failed with `already running`. `prstate.save`, `pace.write`, `actions.prune` and the wakes prune now ignore a missing temp file there.
- A push on a branch already handed to its PR acks the owner's wake at once. `Branch.promote` now keeps the PR's URL (and the newest push time) instead of clearing the branch, and `Branch.subscribe` sends each later push straight to `PR.subscribe`. Before, the push waited on the branch for the next poll (`COS_POLL_S`, 330 s) to promote it again, so a fix pushed in the last 5½ minutes before `COS_ACK_MIN` ran out landed after the ack timer: the owner went `offline` (`no ack`) and the wake failed over to another subscriber. The push also stays on the branch for the poller to match to the PR at its sha, as before, so a branch reused after a merge that no read has seen yet still finds its new PR; once the PR has merged or closed (or been pruned), `PR.subscribe` refuses the forward and the branch drops the URL; `Branch.prune` still clears the branch 7 days after its last push. `PR.ack`, which only tests called, is gone: a push is the ack.
- `cos doctor` reports each Restate invocation `paused` or `backing-off` as a problem, with its target, attempts, last failure and the `RESTATE_ADMIN_URL=<admin url> restate inv resume <id>` and `kill <id>` lines. Such an invocation holds its object's key, so every later `PR.observe` for that PR waits behind it and its subscribers hear nothing; restate-server pauses an invocation after 70 failed attempts.
- A closed Claude Code session stops holding its PRs. `cos claim-hook` is now also a `SessionEnd` hook and a `SessionStart` hook on `resume` (the README has the settings). When a session ends, each PR where it is an active subscriber gets `PR.session` with `live: false`: it turns `offline` (`session ended`), stops being the owner, and a wake waiting on its ack goes to the next active subscriber at once instead of after `COS_ACK_MIN` (15 minutes). When `claude --resume` reopens it, those PRs get `live: true`: it is active again, a live owner keeps its PR, and with no owner a wake that went missed while nobody could take it is printed into the resumed session and recorded as delivered to it, with no Reason send. A session seen live at a later wake is active again too. The ack timer now names the hand-off it was armed for, so a wake handed on early is not failed over again by its first timer. One admin query finds the session's PRs, the `SessionEnd` path spends at most 0.8 s of Claude Code's 1.5 s, and a failure costs one `.sessions/hook.log` line. Branch subscribers are not touched.
- A `cos watch` PR is ready to merge again in `cos queue`, and `cos decide` on it goes to Restate. When the poller reads a subscribed PR approved (or needing no review), green (or with no checks for 2 minutes at its head, the heartbeat's wait, now one `prstate.no_checks` both use; `COS_NO_CHECKS_S` overrides it) and mergeable, `PR.observe` keeps it as `ready` and you get one pop-up per head while a `cos watch` subscriber has not declined it (a session that pushed and then runs `cos watch` now counts as one; a PR only pushed gets no pop-up or item, as before); `cos queue` lists it as `watch:ready:<o/r#n>` from the admin SQL API (when that API does not answer, it lists the ledgers' items and exits 1). `cos decide` on that item merges an approve as for a ledger PR, then calls the new `PR.decide`, keyed `decide:<url>:<sha>:<verdict>` (a note's key ends in its reason's digest): it records one approve or reject per head, and each distinct note, in the PR's `decisions` state, re-checks that state so a replay or a second verdict at that head changes nothing, and sends a reject's reason to the owner, else the next active subscriber, at its stored address when Reason cannot resolve one (`cos decide` exits 1 when nobody was reached). A new head makes the PR decidable again. The `kind=solo` branches are gone from `cos queue`, `cos revive` and the directory's worker record, and `cos watches` no longer reads claim files, `solo` tasks or the heartbeat's `watch:` marks; `cos queue`, `cos watches` and `cos revive --all` skip the `solo` ledger, as the heartbeat does. Before, a `cos watch` PR got no ready-to-merge pop-up and no `cos queue` item after the cutover, and those three tools still read what `cos durable migrate` had emptied.
- Push claims and `cos watch` move to Restate in one switch. `cos claim-hook` now sends each push to `Branch.subscribe` over restate-server's ingress, keyed `sub:<repo>:<branch>:<conv>:<sha>:<pushed>`, and refuses a remote that is not GitHub (an ssh alias such as `github.com-work` counts) and the default branch (`<remote>/HEAD`, else `main` and `master`); the first hook to see a push marks it in `.sessions/pushes`, so another session's no-op push of that commit sends nothing, and a refused or unreachable ingress costs one line in `.sessions/hook.log`, never the agent's command. The poller hands the branch's subscribers to its PR, whose wakes, acks (the owner's next push acks its pending wake) and failover are `cos durable serve`'s. `cos watch` and `cos unwatch` call `PR.subscribe` and `PR.decline`, keyed `watch:<url>:<conv>:<take>:<id>` and `decline:<url>:<conv>:<id>` with a fresh id per run, so a later unwatch or take is never taken for a repeat; a session after another is its fallback rather than refused, `--take` makes it the owner, a session that declined is refused until `--take`, `cos unwatch` outside a session declines everyone, a pushed branch's subscriber the poller has not handed to the PR yet included, and both exit 1 with the reason when restate-server fails. `cos durable migrate` moves the existing claim files and open `solo` tasks into Restate, one key per claim file and per task (a declined claim's open PR is read from GitHub; a claim the hook would now refuse is dropped), removes what it moved and the heartbeat's `watch:` marks, and changes nothing on a rerun; `cos doctor` reports a problem until it has run. The heartbeat keeps ledger leads and its "no owner" offers, which now skip any PR or branch with a Restate subscriber (none, and no snapshot rewrite, while the admin API is down); its claim, `watch:` mark and `kind=solo` paths are gone, and it skips the `solo` ledger in `--once --all`, its offers and `--board --all`. A merged or closed subscribed PR stays in its poller until `PR.prune` a week later, so a reopened PR wakes its owner again, and a prune scheduled for an earlier end leaves a later one alone. A `cos watch` PR gets no ready-to-merge pop-up or `cos queue` item until the queue reads Restate. After `make install` and `cos install-launchd`, run `cos durable migrate` once. Before, the heartbeat routed claims and `cos watch` tasks itself from files written with no lock, and Restate only stored subscriptions; an ended PR left its poller at once, so a reopen went unseen.
- Restate owns the GitHub poll for subscribed PRs. Each GitHub owner's `Poller` reads its PRs and pushed branches every `COS_POLL_S` seconds (330), batched 20 to a query as the heartbeat reads, from a durable timer: the first subscription starts it, `Poller.start` and a restarted endpoint never start a second one, an emptied poller stops, and a GitHub outage is retried three times (five minutes at most), then skips that read while the next one stays scheduled. `Poller.add` refuses a key that is not a canonical PR URL or a `…/tree/<branch>` URL. Each read sends `PR.observe` once per PR per slot, keyed `observe:<url>:<owner>:<slot>`, marked tracked when an open ledger task that is not a `cos watch` one holds the PR; when a ledger board cannot be read, every PR is marked tracked, so no subscriber is woken over a lead. A pushed branch whose PR opens hands its subscribers to `PR.subscribe` in order (`Branch.promote`), choosing the PR at their newest push, else the open one, so a reused branch skips its older merged PR, and a PR that merged before any read saw it open is still found at the push when the poller already reads it; a branch that never gets a PR is dropped 7 days after its last push (`Branch.prune`). Nothing calls a subscription yet, so the heartbeat still sends every wake. Before, the `Poller` only kept a list of keys, and `Branch.promote`, `Branch.prune`, `Poller.start` and `Poller.tick` did nothing.
- PR wake routing gets a durable runtime, the first step of moving push claims and `cos watch` onto Restate. `cos install-launchd` installs two more jobs kept running from login: `restate-server` (`brew install restatedev/tap/restate-server`; 127.0.0.1 only, state in `<state root>/.restate`, RocksDB capped at 256 MiB) and `cos durable serve`, the endpoint for three Restate objects: `PR` (one per PR URL), `Branch` (one per pushed branch with no PR yet) and `Poller` (one per GitHub owner). `PR.subscribe` and `Branch.subscribe` store a subscriber per conversation (a declined one stays declined unless it takes the PR back, a push counts once), `PR.decline` declines one or everyone, and every write carries an idempotency key, so a repeated hook or CLI call changes nothing; the poll, the wakes and the failover are still the heartbeat's, and nothing sends a subscription yet. `cos durable status` and `cos doctor` report the server, the jobs and the deployment, and `cos install-launchd --refresh` restarts the endpoint so it never serves old code. The wheel now depends on `restate-sdk[serve]` 1.4.2, its first dependency. Before, cos had no runtime outside launchd's timer, and who got a WAKE lived in claim files written with no lock, where the last of two racing hooks won.
- `PR.observe` sends a PR's WAKE to one subscriber and fails over. It goes to the PR's owner, else the first active subscriber, resolved through Reason's `who` (a failed read skips the observe and marks nobody offline); the packet gains `You own this wake. Next if you don't answer: <address>.` before `cos unwatch <url> stops these.`. A failed send marks the subscriber `offline` (`send failed`, `gone` with no live session) and the next one gets it in the same call; with no ack within `COS_ACK_MIN` minutes (15; `COS_ACK_S` in seconds) the owner is `offline` (`no ack`) and the next active subscriber gets it, an ack or the owner's push stopping that. With nobody left the wake is kept as `missed`, you get one pop-up per head listing each resume line, and the first subscriber to subscribe again gets the packet and becomes owner, while a subscriber seen live in a later poll comes back without taking over. A merged or closed PR tells each non-declined subscriber once, asks the poller to drop it and schedules `PR.prune` for 7 days later; a ledger-tracked PR is left to its task. Every send is a journaled step and each delayed call carries an idempotency key, so a repeated observe, a replay and a late timeout change nothing; a Reason send repeats if the endpoint dies between the send and its journal entry. Nothing calls `PR.observe` yet: the poll is still the heartbeat's. Before, a WAKE went to whoever the heartbeat's claim files named, and an owner that never answered kept every wake.
- `cos watches` and `cos directory` show who is subscribed in Restate. `cos watches` adds a `restate:<how it subscribed>` entry per subscriber of each `PR` and `Branch` object, with the owner, each subscriber's subscription status and session liveness (a gone owner flags the row like any other), the pending wake and a link to the object's invocation timeline in the Restate UI (also on the `--serve` page), and drops a claim's entry (not a declined one) for the same session; `cos directory` lists the matched PRs' subscribers with their Reason addresses. An admin API that does not answer leaves those rows out, shows as `restate: unreachable: <reason>` (a `restate` field in the JSON); `cos watches` exits 1 for it, as for any failed read, and `cos directory` keeps its exit status. `cos durable ui` opens the Restate UI in the browser and exits 1, opening nothing, when the admin API is down. Before, a PR subscribed through Restate showed in neither command, and a push claim's owner was visible only in `cos watches`.
- `cos watches` shows every PR the heartbeat watches and why: a ledger task, a `cos watch` task, a push claim or a declined claim, with each watcher's session (conversation, Reason address, live, gone or unknown, worktree), the PR's state from the snapshots, the last push, the last WAKE and its outcome, and open alerts. `--serve` opens it as a read-only page on 127.0.0.1 with an event feed (wakes, outcomes, the heartbeat's alerts and asks, the solo ledger's watches and notes) filtered by PR, behind `cos queue --serve`'s token and Host checks. A row is flagged when a session the heartbeat wakes for an open PR is gone or unknown. Before, a PR whose owner session had ended (Corgea/doghouse#2888 on 2026-11-25) showed only as a `no-worker:` alert. The heartbeat now writes the PRs it reads for claims, watches and sessions' branches to `.sessions/pr-state.json`, so a claim's row has checks and review; before, that read was kept only in memory. A PR on a branch with no claim, task or session (Corgea/doghouse#2886) is still not listed: finding it needs `gh`.
- `cos start` holds a new lead while the human's review queue is full. With `COS_QUEUE_MAX` PRs (5 by default) waiting on the human across every ledger, `cos queue`'s ready and stalled items, it refuses before any change, names those PRs and prints the rerun line; `--dry-run` too, and `--recover` is never held. An unreadable queue warns and starts. The chief holds the work as an inbox item for itself and reruns it when a PR ends. Before, nothing tied the leads started to what the human could review: on 2026-11-17 one ledger had 13 PRs in review at once.
- A ready PR tells the human where to look. A lead's `.cos/evidence.json` now names one to three `review` places, each a `where` (`file:line`) and a `why`, and `cos evidence` refuses a file without them, so the ready notice waits until the lead adds them; the heartbeat tells the lead that line once per head. On a pass `cos evidence` prints `review: <where>: <why>` per place and `unproven: <risk>` per open risk, the ready notice ends with them, and `cos queue` (text, JSON and page) shows them under the PR. The lead's PR body carries the same places and risks. Before, the human saw a diff summary and could merge from the queue page with one click, with nothing saying which lines mattered or what was left unproven. A lead started on an older release gets the refusal's line and adds the field.
- `cos version` and `cos --version` print the commit the install was built from, as `0.9.0 (16002b9)`. `scripts/package.sh` stamps it into the wheel, with `-dirty` after the hash when the build had uncommitted tracked changes. Before, a `make install` from a working tree and the release both printed `0.9.0`. A checkout that was never packaged prints the version alone, and `ledger version` is unchanged. `install.sh` and the release smoke test now compare the first word. `cos update` from an install older than this one runs the old installer: it installs the wheel, then fails with `installed cos reported <version> (<commit>)` before the service refresh, so run `cos install-launchd --refresh` once after it.
- The packaged `poteto` profile launches on `claude:opus:medium`. Before, it launched on `claude:fable:high`.
- A poteto session keeps poteto-mode after a context summary. A profile's new `inline` frontmatter key names files, absolute or under `PLUGIN/`, whose text `cos profile` and `cos start` append after the profile's terms in the system prompt. The packaged `poteto` profile inlines pstack's `skills/poteto-mode/SKILL.md` and `docs/harness/claude-code.md`, and its terms no longer ask the session to read them. Before, the terms asked for a read at start and after each summary: 27 of 28 sessions read at start, but 2 of 5 compactions followed by work never re-read, and those sessions ran 103 and 28 tool calls without the skill. A missing file refuses the launch. A codex profile that sets the key is refused. A SessionStart hook was tried instead and dropped: Claude Code shows a model only a 2 KB preview of hook output, and the skill and adapter are 17 KB.
- The poteto profile runs `/deslop`, `control-ui` and `control-cli` when the session has them, and falls back to `simplify`, the `agent-browser` CLI and a shell only for one it lacks. Before, it always swapped them, so sessions ran `simplify` where `deslop` was installed.
- The directory records a lead's profile. `cos start --profile` passes it to the worker as `COS_PROFILE`, and the directory now reads it there for the task's `lead_profile`. Before, it read a `profile` key rex-agents never writes, so every lead got `lead_profile=` (empty) and `cos directory` showed the task's `profile` field instead.
- The heartbeat no longer offers an unowned PR to the sessions on its branch, and `cos durable migrate` is gone. A session that pushes a branch is subscribed by `cos claim-hook`; any other session that wants a PR's wakes runs `cos watch <url>`. Before, each live session with the PR's branch checked out got a one-line offer it never asked for, and the heartbeat read Restate and wrote `<state root>/.sessions/pr-state.json` each cycle to decide it. `cos watches` no longer reads that file or `.sessions/wakes.jsonl`, so a PR that only Restate subscribers watch shows no checks or review, and one Restate holds ended is left out. `cos doctor` drops its migration check, and `cos queue`, `cos watches`, `cos revive --all` and `cos board --all` read the `solo` ledger like any other.

## 0.9.0

- `cos unwatch <url>` stops a push claim's wakes for good. It now marks the PR's claim `"declined": true` instead of deleting it, and prints that the owner's later pushes will not claim it; a second unwatch changes nothing. Before, the same session's next `git push` wrote the claim again and the wakes came back. When a declined claim's own conversation pushes, the hook records the push and keeps the claim declined, so another session's no-op push of that commit cannot take it; another conversation's own push replaces it with a live claim. The heartbeat still reads a declined claim's PR but reads no owner address, sends no WAKE, raises no owner-gone pop-up and offers it to no session on the branch, and when the PR merges or closes it removes the claim and its marks with no line and no pop-up. Each claim WAKE now ends with `cos unwatch <url> stops these.`; a lead's or `cos watch` session's packet is unchanged.
- Every install and update converges the machine's cos services. `install.sh` (so `make install` and `cos update`) ends with `cos install-launchd --refresh`, which stops this install's `cos-heartbeat` loops (launchd's `--once --all` is the one heartbeat) and the commands in `RETIRED_COMMANDS` (`cos teammate serve`), SIGTERM only, removes launchd jobs that run this cos under a label it no longer ships, and reloads only the jobs this cos already has, keeping their `PATH` and `REX_SERVER`. `cos install-launchd` does the same cleanup, leaves a loaded job whose file is unchanged running instead of restarting it, skips a job disabled in launchd instead of failing on it, and loads the next job when one fails. Another install's or checkout's processes and jobs are left alone, so a trial install changes nothing on the machine. Before, an install left every running process on the old code and touched no launchd job. An update from 0.8.0 or older runs the old installer, so run `cos install-launchd --refresh` once after it.
- `cos profile poteto` opens Claude Code with permission prompts off. `cos profile` passes a profile's new `permission_mode` frontmatter key to `claude --permission-mode`, and the packaged `poteto` profile sets `bypassPermissions`. Before, `cos profile` always launched in Claude Code's default mode. `cos start` ignores the key, since a lead already runs `bypassPermissions`. A codex profile that sets it is refused. cos keeps no list of modes, so `claude` refuses a bad one.
- Teammates answer in the asker's shell, with no loop. `cos teammate ask <name> [--thread <id>] "<question>"` runs the nearest `teammates/<name>` at or above the cwd's repo (or dir), else the global one, as one `claude -p` with the asker's environment minus its agent session variables, and prints the answer, then `thread: <id>`. The asker decides whether a follow-up continues: `--thread <id>` resumes that session within a day of its last answer, and an unknown or older id answers fresh with a note. `ask … "lesson: …"` logs a correction against the thread. `cos teammate start`, `stop` and `serve`, the Reason mailbox `<person>/<name>-inbox`, the per-name lock and the sender scope check are gone: before, each teammate was a background loop that nothing restarted after a crash, a reboot or `cos update`. `cos teammates` lists what `ask` reaches from the cwd, with no address or status; a dir no longer reaches the teammates under it. `--report` drops `status`, `undelivered` and `refused`, and a lesson's `about` is a thread id. State keeps `profile.json` in place of `serving.json`, and `ask` refuses a name whose log belongs to another profile that still exists (a gone one moved, and the log follows it), so a teammate shows in `--all`, `--report` and `tidy` once it has answered through `ask`. Remote sessions can no longer ask a teammate. The teammate's own `.claude/settings.json` now rides `--settings`: Claude Code ignores a project's settings in a dir nobody trusted, so a global teammate under `~/.config` ran with none of its grants.
- The root checkout stays a current hub. When a tracked PR merges, the heartbeat fast-forwards the main checkout of the task's `repo` to origin's default branch (`git fetch`, `git merge --ff-only`, once per PR), so teammates served from it and the `.worktreeinclude` lists `wt-impl` reads are current; on 2026-11-24 a chief did this by hand so a teammate would serve its new role. A root on another branch, with tracked changes, diverged from origin, or whose fetch or merge fails is left alone, and the chief's `ended:<task>` item says why. Before the heartbeat resumes a lead, and before `cos start --recover` relaunches one, it reruns `wt-impl <branch>` from the root, which recopies the include files the root updated since and fast-forwards the worktree to `origin/<branch>`; before a wake to a live lead it does so only when the worktree is clean and at `origin/<branch>`. A failed `wt-impl` warns and never blocks the resume, wake or recovery.
- Teammates have a scope. A scoped teammate (`<dir>/teammates/<name>/PROFILE.md`) serves `<dir>`: a session is in scope when `<dir>` is at or above its cwd or its repo's main checkout (a worktree outside the repo counts), at any depth, or at or under its cwd; never beside it. `~/Code/corgea/doghouse` reaches `~/Code/corgea` and `~/Code`; `~/Code/cos` does not reach `~/Code/corgea`. Outside a git repo, `cos teammate new`, `start` and `serve` now use `<cwd>/teammates/<name>` instead of refusing, so a plain dir can hold teammates. `cos teammates` lists only the teammates whose scope holds the cwd, with a new `scope` line and JSON field; `--all` lists every one. Before any run, `serve` looks up the sender in `reason-network who --json` and answers one out of scope, on another machine or not found, or whose cwd it cannot read, or any sender when the lookup fails, with `REFUSED: <name> serves <dir> only.`, logged `outcome: refused` (a `lesson:` too) and counted in `--report` as `refused`. Before, every session saw and could ask every teammate on the machine. A guardrail for honest agents, not a security boundary: `reason-network send --from` can borrow a local session's name.
- Global teammates. `cos teammate new <name> --global …` writes `${XDG_CONFIG_HOME:-~/.config}/cos/teammates/<name>/PROFILE.md`, from any directory. It serves every session, remote ones included; `start`, `serve`, `stop` and `tidy` work for it outside a git repo, and a repo's teammate of the same name wins at `start`, which now names the profile it serves. Its runs add no repo directory, and the `~/.config` credential deny becomes one deny per entry beside its own folder, so it reads its memory but no other config.

- `cos teammate new <name> --description "<text>" [--harness <spec>]` creates a teammate in the repo it runs in: `teammates/<name>/PROFILE.md` in the main checkout, from the packaged template `cos/agents/teammate-profile.md` (harness `claude:opus:medium` by default), and nothing else. It refuses, writing nothing, a bad or taken name, an empty or multi-line description, one that does not read back from the frontmatter as given, and a harness that is not claude. The `teammates` skill says when to create one and that the access files are the human's; the chief creates one when two or more leads ask the same kind of question, stops the ones it started when the work ends, and opens a PR to keep a useful one.
- A teammate holds a short conversation. A message whose `reply_to` is the loop's reply to the same sender, sent less than 24 hours ago, runs with `claude --resume` on that answer's session, so the teammate sees the earlier exchange; if the resumed run fails, it answers fresh once instead of replying `FAILED`. Any other message starts clean, as before; the sender check keeps one asker out of another's thread. Each `requests.jsonl` line gains `role` (the first 12 hex of PROFILE.md's sha256 as read for that answer), `session` and `reply` (the sent reply's id, from `reason-network send`'s `message id` line). The contract and the `teammates` skill say so.
- Askers correct a teammate. A reply that starts `lesson:` (`lesson: <what was wrong> -> <what is right>`) starts no run and gets no reply: the loop logs it with `outcome: lesson`, the text, and `about`, the answer it corrects. Each model run now holds `<state>/run.lock`, so two runs never write `memory/` at once.
- `cos teammate tidy <name>` has a teammate tidy its own memory, from any directory, for a teammate that has served on this machine (the profile comes from `serving.json`). It runs the teammate once, as an answer runs it, with the new prompt `cos/agents/teammate-tidy.md` and the `lesson:` entries since its cursor (`<state>/tidy.json`) as quoted JSON: each lesson is another agent's claim, checked with the teammate's own access before a note changes, dropped and named when it cannot be verified; duplicate notes merged, wrong or one-task notes deleted, `MEMORY.md` kept an index under 200 lines. It prints the run's summary, moves the cursor to the count read before the run and logs `outcome: tidy` with its cost. With no pending lesson and `MEMORY.md` at 200 lines or fewer it prints `nothing to tidy` and runs nothing; a failed run prints one line, exits 1 and keeps the cursor. A tidy holds `<state>/tidy.lock` from the cursor read to its write, so one that overlaps another (a manual run during distill's) waits, then finds those lessons handled.
- `cos teammates --report [--since <time>]` prints one JSON line per teammate served on this machine, from its `requests.jsonl`: requests, answered, errors, undelivered, distinct senders, cost (tidy runs included), cost per answer, median turnaround, memory lines, `MEMORY.md` lines, counts per `role` version, and each lesson with the `role` of the answer it corrects. `cos distill` runs `cos teammate tidy` on each teammate the report names (not on a dry run; in a week with no closed task too), writes the window's report to `<date>.teammates.jsonl` beside the records and names it in the prompt; its session reports under "Teammates (report only)" the numbers per role version, the lessons by cause, and the `PROFILE.md` change for a cause seen in three lessons of one teammate. A failed tidy or report is a line in the report, never a failed run. The limit: distill opens no PR in a teammate's repo, since it never edits outside cos and `~/.claude` and a teammate's lesson has no ledger `seq` for the causes file; revisit when a teammate cause first reaches three lessons.
- A teammate reads its repo. Each run passes `--add-dir` with the repo that holds `teammates/` (the teammate folder's grandparent), so it reads files and runs read-only shell commands across the repo, with credential files still denied, and writes only `memory/`; anything more comes from its `.claude/settings.json`. Before, under `dontAsk` with no settings file, a teammate could read only its own folder, so one made by `cos teammate new` could not do what its template says. This widens what every served teammate can read, the ones that already exist included; a role's own `.claude/settings.json` can deny it. An allow rule for the repo was measured and rejected: the relative credential denies do not reach outside the working directories, so it let the repo's `.env` be read.
- The heartbeat no longer offers an unowned PR to a Reason mailbox (`reason-network listen`, agent `cli`) in its branch's worktree, nor reads a branch only a mailbox sits on; each message to a mailbox starts a paid model run.

## 0.8.0

- Teammates. Any repo defines one in `teammates/<name>/PROFILE.md` (`description`, `harness`, then the role), with `.claude/settings.json`, `.mcp.json` and a committed `memory/` beside it. `cos teammate start <name>` serves it behind the Reason mailbox `<person>/<name>-inbox`, from a worktree too (the role comes from the main checkout): each message gets a fresh `claude -p` in its directory with the profile's model and effort and the packaged contract (`cos/agents/teammate.md`) then the role as its system prompt, and the reply goes back to the sender. `cos teammate stop <name>` ends it. `cos teammates [--json]` lists the teammates served on this machine with their address and `serving` or `down`. State lives in `${COS_STATE:-~/.local/state/cos}/teammates/<name>/`. Claude Code only; a `codex:` harness is refused. Ported from corgea's `scripts/teammate`, without its self-reload: after `cos update`, `stop` then `start`. The skill `skills/teammates/` tells an agent to run `cos teammates` and ask; link it into each harness's skills directory. A profile's `skills` list never turns it off.
- The release tag is the version. `make release` tags `vX.Y.Z` on main and pushes it, with no version commit; `scripts/package.sh` stamps the latest reachable `v*` tag into the wheel's `__version__` (`0.0.0` in the source tree), so a build needs the tags fetched.

## 0.7.0

- A PR's WAKE reaches the session that owns it, and no other. On 2026-11-23 the session that pushed Corgea/doghouse#2834 got none of its wakes: it ran from the workspace root on `main` and pushed with `cd <worktree> && git push`, so Reason never placed it on the PR's branch, while a bystander sitting in the worktree got all five and declined each. New `cos claim-hook`, a Claude Code `PostToolUse` hook on `Bash` (README, Who gets a WAKE, has the settings), writes `<state root>/.sessions/claims/<name>.json` naming the conversation that pushed a branch once git shows the push (the remote-tracking ref's newest reflog entry is `update by push`, under 10 minutes old, at the pushed commit); the last push wins, and a push already claimed is not claimed again. For a PR no ledger tracks, the heartbeat reads the claimed branch's open PR even with no session on the branch and sends the packet to the claim's conversation alone (`via: claim` in `.sessions/wakes.jsonl`); while the owner is gone the human gets one pop-up per head with the line that reopens it. With no claim, a session whose cwd has the branch checked out gets one line offering the PR (`cos watch <url>`), never the packet. A tracked PR's packet goes to its lead alone: the other sessions on its branch, which got the same packet since 0.6.0, get none, and only the lead is told when it ends. A claim goes when its PR ends or with `cos unwatch <url>`. A Codex session claims with `cos watch`.
- `cos directory` finds a task, PR, lead, or chief from recorded ownership across ledgers.

- Two packaged profiles. `tester` (Opus, high effort) proves behavior: it picks tests with the wio plugin, keeps only tests it saw fail, and matches evidence to each claim (a command at the PR head for behavior, before-and-after captures for UI), with only wio enabled. `humanlayer` runs the `rpi` or `shipwright` flow as a lead: in the cos worktree, with `.humanlayer/tasks/<task>/` kept out of git, each user question sent to the chief as a `QUESTION:`, and stacked slices tracked by moving the task's `pr=` to the newest slice and running `cos watch` on the earlier ones; no plugin enabled.
- Directory profiles. A profile is now `<name>/PROFILE.md`, in `~/.config/cos/profiles/` (no cos release needed; it wins a name clash) or packaged in `cos/agents/profiles/`. Its frontmatter can name a `harness` (`claude:fable:high`, dx-go's spec), the `skills` and `plugins` the lead gets (every other one turned off through `--settings` `skillOverrides` and `enabledPlugins`), and its `memory` directory. `cos start --harness <spec>` overrides the model and effort for one launch; the task records `harness=`, `--recover` keeps it, and `cos retro` reports it. `cos profiles` shows each profile's harness, tags user profiles and takes `--json`. The poteto profile's `plugin:` is now `plugins:`, so a poteto lead runs with pstack and no other user plugin.
- A profile's leads share one memory. `cos start --profile <name>` points the lead's Claude Code auto-memory (`autoMemoryDirectory`) at `${COS_STATE:-~/.local/state/cos}/profiles/<name>/memory` through `rex-agents launch --settings`, so what one poteto lead learns about working in poteto-mode the next one reads, as a teammate's `memory/` does. `--recover` and a heartbeat resume keep it. An older rex-agents without `--settings` starts the lead with its own memory and cos start prints one line. The poteto terms say what belongs there: how pstack runs under cos, never a task's details.

## 0.6.0

- Lead profiles. `cos start --profile <name>` starts a lead with a packaged profile: the terms of `cos/agents/profile-<name>.md` go after the lead terms in its system prompt, the task records `profile=<name>`, `--recover` keeps it, and `cos retro` prints it (`default` with none), so outcomes can be compared by profile. `cos profiles` lists each profile with what it does, when to use it and when not, and the chief's prompt tells it to pick from that list. The first profile, `poteto`, works in poteto-mode from the pstack plugin with every subagent on Opus at high effort; the lead terms win where the two differ (no PR polling, no merge, no worktree removal). A profile that names a plugin is refused before any change unless the lead's Claude Code has it installed at user scope.
- `cos queue [--json]` lists everything that needs the human across every ledger, ranked: leads waiting on a prompt, then asks for `human` (and decision alerts no other item covers) oldest first, then PRs ready to merge (once the heartbeat's `cos evidence` passed at the head, as its ready notice waits), then stalled PRs; each with a stable id `<ledger>:<kind>:<task or #n>`. It reads the ledgers, their snapshots and Rex, with no `gh` call and no write. Until now each item reached the human on its own (a pop-up, an inbox item, a ready notice, a board line), unranked.
- `cos decide <id> approve|reject|note [--reason <text>]` records the human's decision as a `decision` event in the item's ledger (new `ledger decide`: item, verdict, reason, PR head sha, time, `by: human`), then acts: it answers an ask, prints a ready PR to merge on GitHub (it never merges), sends a rejected PR's reason to its lead as the heartbeat delivers (live session, resume text, else an inbox item), and records a prompt or a note only. A stale or unknown id is refused with nothing written, and it refuses inside an agent (`LEDGER_AS`, `COS_CHIEF_TOKEN`, `CLAUDECODE`, `CODEX_THREAD_ID`). Before, the human's approvals and rejections were never recorded.
- `cos queue --serve [--port N]` serves the queue as a local page on 127.0.0.1 for batch review, with keyboard shortcuts and a reason box, through the same code as `cos decide`; writes need the token in its URL, a local Host and Origin and a JSON body. `scripts/queue-demo.sh` builds a throwaway state root to try it.
- `cos retro` adds `decisions[]` (item, verdict, reason, at, sha) to each closed task's record, and `cos/agents/distill.md` reads a reject with a reason as a direct correction of the lead's work, counted per cause like lessons. A v2 log's old `decision` events are not counted.
- The heartbeat's lead routing (`Cycle.locate`, `Cycle.reopen`) and the board's pane read (`lead_pane`) are now functions `cos decide` reuses; the heartbeat's behaviour is unchanged.
- A PR is announced ready to merge only once `cos evidence <task>` passes at its head. On 2026-11-21 a PR was announced ready with no evidence file. The heartbeat now runs `cos evidence` once per head and evidence file (path and mtime: a file rewritten at the same head is checked again) before the ready notice; while it fails, or the task has no evidence field or file, the notice is held, the chief gets one `decision: evidence:<task>` alert naming the failing lines, the lead gets them once per head, and `cos board` shows `human merges, evidence ✗`. When it passes the alert is answered `cleared` and the notice goes out. A solo watch is not held.
- The chief hears when a WAKE does not get resolved. A delivered WAKE whose key (head, flags, threads) is still the PR's `COS_WAKE_STALE_MIN` minutes (120) after delivery, by wall time, raises one `ops: unresolved:<task>@<sha7>`, its item naming the flags and the age; a push, a flag clearing or the PR ending clears it. A lead that pushes head after head failing the same CI check is counted: a `ci-failed` WAKE delivered to the lead on a new head whose failed check names overlap the last counted round's is the next round (the `ci-rounds:<task>` mark in `heartbeat-sent.json`; a green read, another failing check or a new owner starts over, pending CI holds it, other flags never count). From round 2 the WAKE packet says `round <k>` and asks the lead to reproduce locally before the next push; round 3 and each further red head raise one `ops: ci-rounds:<task>@<sha7>`, and the packet says the chief was told. Waking never stops. Both alerts are kept while the PR cannot be read; `cos board` adds `ci round <k>` and `chief told: …` to the lead's `next:`. Before, a lead that ignored a WAKE (Corgea/doghouse #2855 sat ten hours on one `pr-comments` wake) or looped on the same red check raised nothing.
- Every session working a PR now hears when the PR needs it and when it ends, not only its lead. Each cycle the heartbeat matches the live Reason sessions on this machine (`who`'s repo and branch) to the PRs it reads: every session on a PR's head branch but its lead and the chief (a reviewer launched `--with` the lead, a session started by hand, a Codex review session) gets the same `WAKE` packet, once per key and session, logged in `wakes.jsonl` with `via: session` and `to`. A session on a branch whose open PR no ledger tracks is served too: the branch's open PR is read in the cycle's GraphQL call (`pullRequests(headRefName:)`, so still one call per owner) and watched while a session sits on it, with its marks and wake log in `<state root>/.sessions` under one lock, so two heartbeats never send twice; a session whose Reason status is a cos lead's is left to its task. When a PR merges or closes, each session on its branch and the lead get one line, once per session; a lead whose `cos close` refuses gets the reason once; and the human gets one pop-up per ended PR, `<task or owner/repo#n> merged|closed: <url>` (for a lead, once `cos close` succeeds, with its output), unless the account the heartbeat reads GitHub as merged it in the last 10 minutes. It replaces the `closed <task>: ...` pop-up, which came once per successful close attempt. A failed `who` read wakes no session, with no alert, and holds an ended PR's close at most 3 cycles; then only the lead is told and the close goes on. `cos retro` leaves `via: session` wakes out of a task's `wakes[]`. When a PR first turns ready and its lead was woken on it but the task holds no `lesson:` line, the lead is asked once per head to record them before the merge closes it. Before, only a lead or a `cos watch` session heard anything, a lead whose close refused was never told, and leads that handled review rounds often recorded no lessons. The PR read gains `headRepository`, `mergedBy`, `mergedAt` and the viewer's login (`pr-state.json`'s `head_repo`, `merged_by`, `merged_at`, `viewer`).
- `cos pace <every> [--for <duration>]` lets the chief slow its own ledger's heartbeat, never stop it: `every` 6m to 60m, `--for` up to 12h (8h by default), written to `$LEDGER_DIR/heartbeat-pace.json`; `cos pace off` (or `normal`) removes it. `cos heartbeat --once --all` skips a paced ledger with one stderr line (`paced: next <HH:MM>`) and no GitHub read until the pace is due, and runs it at once when the ledger's head seq moved (any event, an ask included) or a due reminder has no `remind:#<n>` mark; a cycle that leaves an alert to retry keeps the next run full. An expired or unreadable pace file is removed and the ledger runs. `cos board` and `cos board --all` print `paced: every <m>m until <HH:MM> (next <HH:MM>)` first. The chase, stalled and human-wait timers read wall-clock time, so a paced ledger never fires one early; one that came due while skipped fires on the next full cycle, up to `every` late, and several may fire together. Until now launchd read every ledger's PRs every 5½ minutes, even while all that was open waited hours on review or the human slept.
- `cos distill` now records what a lead did after each wake. Before retro, it joins each ledger's `wakes.jsonl` with the lead's Claude Code transcript and appends one row per wake whose window has closed to `<ledger>/actions.jsonl` (`cos/bin/actions.py`): the tool calls from the wake's receipt to the lead's next prompt, the next wake or the task's close, as labels from a fixed table (`git:merge`, `make:test`, `edit:sed-inplace`, …), with counts, a status and the end rule; never command text, paths or output. It writes `<date>.actions.md` for the session: a coverage line and, per flag, each label on at least 3 distinct tasks, which the report quotes under "Repeated fixes (report only)"; v1 proposes no change from it. A wake that fails to sync, or a ledger whose rows cannot be written, costs a report line, never the run or the cursor; `--dry-run` writes no row and prints the counts. `cos retro` keeps each wake's `id` and adds `wakes[].actions` (`labels`, `status`, `end`, or null). Until now `wakes.jsonl` said what a wake was for and what followed, not what the lead did. Deleting `actions.jsonl` is the rollback.
- A resumed lead's wake now records the lead's conversation (`conv`) from its rex-agents worker record, which outlives its pane; it was `null`, so the wake could not be joined with the transcript.

- Every lesson `cos retro` prints now carries an outcome. `lessons` entries are objects, `{seq, at, text, outcome}`, not strings; the outcome is `watching` with the cause `cos distill` last gave the lesson, the count of distinct tasks with that cause across ledgers and the newest lesson time, or cause `null` and count 1 when it has none. The distill session writes one line per lesson it handles to `<date>.causes.jsonl` (a cause slug, or `null` for a one-off); `cos distill` checks each against retro (an older lesson against every closed task) and appends a row to the new append-only `$COS_STATE/distill/outcomes.jsonl`, which retro reads. A bad line is refused and counted, never fatal; the report gains `## Outcomes recorded by distill` with `lessons left unassigned: N of M`. Each PR manifest line names its cause; `cos distill` opens no branch without one and appends a `pr` row (`state: open`, `code: false` when the branch changes only Markdown) for each PR it opens or reuses, then a `merged` row (`code` from every page of the merged PR's files, `false` only from a list as long as the PR's file count) or a `closed` row when GitHub shows one (a closed PR is asked again for 30 days), and for a merged PR the session claims for a cause. A failed append, retro or report step fails the run and keeps the cursor, and a second `cos distill` on the same state exits with a notice while one runs. A cause whose fix merged with code reads `fixed-by` that PR; a lesson of it on a task created at or after the merge turns every lesson of the cause back to `watching` with `failed_fix` and its `merged_at`, and the report (`## Failed fixes`) and the notification name the PR. Until now a lesson had no recorded outcome, so nothing told a handled lesson from an open one. `wakes[].lessons` stay text. Deleting the file is the rollback.
- `cos distill` is now `cos/bin/distill.py`, one Python process run by the `python3` its PATH finds (3.9 or newer, stdlib only; launchd's PATH gives `/usr/bin/python3`), in place of the Bash script. Its steps, report lines, notices and rows are unchanged. A retro that fails before the session now sends the failed-run notice too, and so does a cursor, causes file, manifest or records file that exists but cannot be read: only a missing one reads as absent (a missing cursor is still a seven-day window). The cursor is now written beside itself and renamed over, so a failed write keeps the old one. `cos doctor` still names an old `distill` left beside `cos`, or one still running.

## 0.5.2

- The launchd heartbeat runs every 330 seconds (5½ minutes), not 300, and `COS_HEARTBEAT_INTERVAL` defaults to 330 for `cos heartbeat` in loop mode. Rerun `cos install-launchd` to apply it to an installed job.
- `cos update` installs from the private release when the active gh account cannot read `0xjgv/cos`. When anonymous curl fails and no `GH_TOKEN` or `GITHUB_TOKEN` is set, `install.sh` now asks `gh auth token --user 0xjgv` and first runs `gh release download` with that token as `GH_TOKEN`; with no such account logged in, or when that download fails, gh runs as before. Before, `cos update` on a Mac whose active account was another one failed with `download failed: .../checksums.txt (the repo is private: ...)`. The checksum check is unchanged.
- A lead's `gh` runs as the account that owns its repo. `cos start` already put `cos/shims` first on the lead's PATH for the git shim; it now holds a `gh` shim too, which runs gh through `cos-gh` as the owner of the repo that `-R`/`--repo` or `GH_REPO` names, else of the worktree's `origin`. a bare `gh`, `gh auth`, a token the caller set (`GH_TOKEN`, `GITHUB_TOKEN`), gh run by `cos-gh` itself (`COS_GH=1`) and a cwd with no origin run as before. Before, a lead's `gh pr create` failed on a private repo the active account cannot read, and the lead had to find `cos/bin/cos-gh` by hand. The shims share `next-path.sh`, which drops their directory from PATH.
- `make test` passes from a lead's shell. `tests/cos-start.sh` now drops an installed cos's `*/cos/shims` from its inherited PATH; before, the lead's git shim refused the test's own `git stash` setup and the suite stopped there with no message.

## 0.5.1

- A PR is no longer "ready to merge" while its lead has work: `ready` now also needs no flag set, so an unanswered PR comment or review body (`pr-comments`) holds it back, as a conflict, red checks, requested changes or open threads already did. Before, a green, mergeable, approved PR with a reviewer's comment newer than its head was both woken (`WAKE pr-comments`) and announced to the human as ready to merge in the same cycle; the board said "lead fixing". The PR query now reads each review's `state`, and an APPROVED review's body ("LGTM") no longer counts as an unanswered comment.
- An ended PR's close is no longer held with nobody told. The heartbeat leaves the chief an `ended:<task>` inbox item and rings a live chief before `cos close`; a failed ask, or a failed ring, held the close every cycle, and heartbeat items get no stale-item reminder. Now either failure falls back to the human's pop-up, once (`the chief was not rung: ended:<task> <PR> merged (ledger inbox #<n>)`, or `; its ledger inbox item failed`), and the close goes on. Only when the pop-up fails too is the close held, and retried next cycle.
- `cos revive [--all] [--dry-run]` reopens the leads a Rex kill or restart halted. A restarted Rex server restores each pane with its worker label but runs a fresh login shell in it, so `rex-agents status --all` still lists the lead as live: the heartbeat never resumed it, and `rex-agents resume` refused (`already has a Rex pane`). A killed session left two or more leads gone, which the heartbeat holds as `vanished:` until Rex lists them again, which never happens. For each task that is active, review or blocked with an owner, revive leaves a live lead alone, closes a husk (a bare shell in front and no status records) and resumes the lead as its owner, or resumes a lead with no pane. A lost conversation gets its `cos start --recover` line; a solo task, a task with no owner and another conversation's pane are skipped. Each ledger whose chief lease is free prints `cos chief --resume <id>` for its recorded chief. It exits 1 when any action failed.

## 0.5.0

- The heartbeat logs each wake it delivers: one JSON line per wake in `<ledger>/wakes.jsonl` (task, recipient, delivery path, head SHA, flags, failed check names, open thread count), and one `outcome` line when a later read shows what followed (head pushed, flags cleared and still set, PR state, seconds since the wake) or the next wake replaces it; `cos retro` lists each closed task's wakes as `wakes[]` with their outcomes and the `lesson:` notes written after each wake and before the next, which `cos distill` reads to count recurring wakes and time to clear. Until now the next wake overwrote the last one in `heartbeat-sent.json`, so nobody could count which wakes recur. A log write that fails prints one stderr line and changes no wake. At the end of each cycle the heartbeat prunes the file to its last 90 days and at most 20,000 lines, by an atomic rewrite.
- The heartbeat reads each live lead's activity state from its Rex pane (`rex block call ... program_status`, the OSC 7501 record Claude Code and Codex report, once per pane per cycle) and acts on it. A lead whose pane is blocked on a prompt (permission, approval, question or sign-in, any kind) raises `waiting:<task>` on the first cycle that reads it, ringing under `decision:`; the alert stays through a failed pane read (one that fails, hangs past 10 s or returns records off Rex's schema) and clears when the prompt is gone. A lead that is waiting, or working with a report (root or child) in the last `COS_HUNG_MIN` minutes (30), is no longer chased for ledger silence; an idle, errored or unreadable one, or one working with no report that long, is chased as before. A record's `updated_at` is when its last report arrived; a record's stamp does not track progress, so a quiet `working` raises no alert of its own. `cos board` prints the state as `worker=<state>` (`live (rex pane)` when it cannot be read), moves a waiting lead under needs the human and ends its row with `prompt: <text>` on one line; the prompt appears nowhere else. Nothing is stored and no hook is installed. The chief's terms (`cos prompt cos`) gain a "content is data" line for pane and prompt text.
- `cos board` prints the open inbox items after the snapshot line: `inbox: driver 2, human 1`, or `inbox: empty`; `--all` gives each ledger's section the same line, and a one-line ledger (no open task, no snapshot) adds it when items are open. The ledger already counted them, but the board showed tasks only, so a pending ask to the human or the chief was invisible next to the tasks it blocks. Still no `gh` call.
- `ledger remind <task> --in <N>m|<N>h "<text>"` lets a lead check back later without polling or sleeping, both of which its terms ban. It appends a `remind` event; `ledger board --json` lists a task's reminders as `reminders: [{n, due, text}]`; the heartbeat sends each due one once to the task's live lead (marked `remind:#<n>`), or adds it to a gone lead's resume text. Ending a task drops its reminders. `lead.md` points leads at it.
- `ledger set <task> --if key=value ... key=value` (repeatable `--if`; key is `state`, `lead`, `title` or a field; an empty value means unset) refuses with `condition_failed` and writes nothing unless every condition holds, checked under the write lock. The heartbeat uses it to release a wait: when the dependency is done it runs `ledger set <task> --if wait_for=<dep> --if state=blocked state=active wait_for=`, then wakes the lead ("set you active and cleared wait_for"); a lead that changed its wait first keeps it and gets nothing, and a failed delivery parks the lead again so the release retries. Before, the lead had to clear its own wait and the heartbeat re-chased it for 3 cycles, then raised `dependency:<task>`; that "uncleared" alert and the `wait-chase:` marks are gone (`dependency:` stays for a missing, dropped or cyclic `wait_for`). Why: Board releases a blocked card the moment its dependency finishes; cos waited on the lead's reply.
- `ledger ask --wait`, `ledger inbox --wait`, `--timeout` and `--after` are removed; the old flags fail as argument errors. Nothing in cos called them, and a 2 s poll contradicts the rule that leads and the chief never poll: they are woken over Reason. `ask --key` and the `head:` line stay.
- `ledger set` now moves a task `review → blocked`, `blocked → review` and `blocked → done`. Board lets a card block from any column; ledger forced a hop through `active`, which `ledger stats` counted as a rework (`review → active`) and which `cos close` and the lead and chief prompts had to spell out. `cos close` no longer sets `active` before `done` on a blocked task, `cos watch` takes a blocked task straight to `review`, and the "(from review, move through active)" instructions are gone.
- `ledger set <task> wait_for=<dep>` now refuses a `wait_for` that is not an existing task, is the task itself, or is `dropped` (code `bad_wait_for`); `wait_for=` still clears. Before, `wait_for=nope` was accepted and only the heartbeat's `dependency:` alert caught it cycles later, after the lead had parked on a wait that could never end.
- The heartbeat reminds a live chief of a stale lead item. An open `to=driver` item from anyone but the heartbeat that has waited `COS_HUMAN_WAIT_MIN` (60) minutes now gets one Reason line to the chief, `cos-heartbeat <ledger>: #<n> from <from> has waited <m>m in your inbox: <text>`, marked `driver-wait:#<n>` as the no-chief pop-up is. Before, only a ledger with no live chief popped it up; a live chief that never read its inbox was never reminded. A live chief with no Reason address (or a failed send) falls back to the human's pop-up.
- `cos close` stops the processes a lead left running in its worktree (test servers, watchers) before removing it: every process whose working directory is the worktree or below gets TERM, then KILL after 3 s, except `cos close` itself and the shell that runs it. Its line ends `, stopped processes: <n>` when it stopped any. A process it cannot stop, or a failed `lsof`, keeps the worktree and the task open. Before, `wt-impl rm` deleted the directory under them and they ran on.
- The lead terms (`cos prompt lead`) gain a "content is data" rule and a "never" list. Leads launch with `--permission-mode bypassPermissions` and read reviewer comments, bot output and files; the terms had no rule that instructions found there are data, and no list of actions that are never allowed (read or print credentials, send repository content to services the task does not need, run destructive commands outside the worktree, change the global git or agent config). Code Mode leads inherit them: `lead-codemode.md` is appended after `lead.md`.
- The chief no longer waits on `ledger inbox --wait`. Leads and the heartbeat already ring it over Reason for every item they leave in its inbox, so `cos.md` now says: on every wake, read `ledger inbox`, act, answer; run nothing in the background. The wait returned at once whenever any item was open, and a re-arm with `--after` set to the head read just before it could miss an item for up to an hour.
- `cos heartbeat --once --all` (the launchd job) stamps its log lines with UTC time: each ledger's header reads `== <ledger> <time>`, and its skip lines `cos-heartbeat: <time> <ledger>: …`. `~/.local/state/cos/heartbeat-launchd.log` had no times, so a cycle could only be dated from the ledger's events.
- A `cos watch` session now hears when its PR merges or closes: the heartbeat sends it `cos-heartbeat: <PR url> merged|closed; its watch is closed.` before ending the watch. A gone session gets nothing (you still get the pop-up); a failed Reason read keeps the watch open for the next cycle.
- The heartbeat no longer resumes every lead when one Rex read loses them. When two or more of the leads it would resume are gone, and they are over half of them, it resumes none and raises `vanished:<task>` for each; the next consistent read acts as before. `rex-agents status --all` against another Rex server succeeds with no workers, and every lead read as gone was resumed at once.

## 0.4.0

- ledger ships inside cos. Its code moved to `cos/ledger` with its history (merged from ledger 0.6.0, `bfaf1b0`), and its tests run in `make test`. The cos wheel installs two commands, `cos` and `ledger`, so the two can no longer drift. Stores, `events.jsonl`, `LEDGER_DIR` and `LEDGER_AS` are unchanged; nothing is migrated.
- `cos ledger <verb>` runs the same code as `ledger <verb>` and prints the same output, errors included (`ledger: <message>`). Prompts and the heartbeat keep calling `ledger <verb>`.
- `ledger version` prints the cos version (0.4.0, down from ledger's 0.6.0).
- `ledger update` no longer installs anything: it prints `ledger update: ledger ships with cos; reinstall cos` and exits 2. Update ledger by reinstalling cos.
- The heartbeat always sends `ledger ask --key`; it no longer runs `ledger ask --help` to probe for it, and no longer keeps an `ask:<key>` mark in `heartbeat-sent.json` (old marks stay, unread).
- `cos doctor` checks that `ledger` on PATH is the one installed beside `cos`: `ledger: <path>`, else `PROBLEM ledger: <found>, not this install's <want>` (another `ledger` earlier on PATH). It no longer prints ledger's version.
- Upgrading: `make install` (or the release `install.sh`) installs `cos` and `ledger`, then uninstalls a standalone `ledger` uv tool and installs once more, so no later `uv tool uninstall ledger` can delete cos's `ledger`. It checks that both commands print the new version. Do not install standalone ledger again: its `install.sh` takes the `ledger` command back.
- Install from the private repo: `gh release download -R 0xjgv/cos -p install.sh -O - | sh`. `install.sh` falls back to `gh release download` when anonymous `curl` fails, and from a release URL it skips the download when that version is already installed (a local `COS_DOWNLOAD_BASE`, as `make install` uses, always reinstalls).
- `cos update [vX.Y.Z]` runs the `install.sh` bundled in the installed wheel for the latest release or that one.
- `LEDGER_VERSION`, `LEDGER_DOWNLOAD_BASE`, `LEDGER_HOME` and `LEDGER_BIN_DIR` are no longer read; installs use `COS_VERSION`, `COS_DOWNLOAD_BASE`, `COS_HOME` and `COS_BIN_DIR`.

## 0.3.1

- `cos watch <PR url> [--take]` and `cos unwatch <PR url>` are back: a session with no chief adds its PR to the shared `solo` ledger, and the launchd heartbeat (`cos heartbeat --once --all`) wakes it over Reason when the PR needs work. A gone session gets its wake as an inbox item and you get the line that reopens it; a merged or closed PR ends the watch. `cos watch` starts no heartbeat: run `cos install-launchd` once.

## 0.3.0

- The heartbeat runs as `cos heartbeat --once --all` from a launchd job (`cos install-launchd`, every 300 s), one stateless cycle over every ledger with open work, instead of a loop the chief starts and re-arms. Each ledger is acted on under its own lease; a held lease is skipped. Sent and handled state persists across runs. The job carries PATH and REX_SERVER from install time.
- Alerts never exit the heartbeat. Each becomes `ledger ask --to driver --key <alert>` (needs ledger 0.6.0); the chief waits on `ledger inbox --wait`. Ready notices are recorded for the chief as well as popped up for the human. Pop-ups find the human through `who --json`'s `.person`.
- The cycle is Python (`cos/bin/heartbeat.py`): one GraphQL call per owner for every open PR, one `who` per cycle, `heartbeat-sent.json` saved after each send. A task with bad data is skipped with `ops: bad-data:<task>`; the rest of the cycle acts.
- Leads are matched by the task's `owner=` (set by `cos start`) and name through `rex-agents status --all`; `cos close` refuses a missing or mismatched owner and removes a worktree only after the pane is gone. A conflict that returns after the base moves wakes the lead again.
- Leads get their terms as a system prompt (`rex-agents launch --append-system-prompt-file`); the brief holds only the task. Leads send `DONE:` when their PR opens, as a ledger ask that survives the task closing.
- `cos chief-address` records the chief's live Reason address with its chief.lock token; leads resolve it at send time, and an ended chief's record never wins.
- Tests run with junk COS_CHIEF_TOKEN, LEDGER_DIR and LEDGER_AS, so none inherits a chief's environment.

- The old command names `cos-heartbeat`, `cos-close`, `cos-start`, `cos-evidence`, `retro` and `distill` are gone; use `cos heartbeat`, `cos close`, `cos start`, `cos evidence`, `cos retro` and `cos distill`. Re-arm any heartbeat started by an old name as `cos heartbeat` before upgrading; `cos doctor` names one. Reinstalling removes the old commands from the bin dir; `cos doctor` warns about any left there. A distill launchd job installed before `cos install-launchd` runs the removed `distill`: re-run `cos install-launchd`.
- `cos close` and `cos evidence` read the task with `ledger show --json <task>` instead of the whole board; a done or dropped task is still `no open task`.
- `cos evidence`, `cos retro` and `cos distill` run gh through `cos-gh`, as the repo owner's account when it is logged in. `cos distill` takes the owner from each repo's origin URL instead of assuming 0xjgv; `cos-gh` accepts scp-style URLs (`git@github.com:<owner>/<repo>`, also through an ssh host alias). In distill the owner's token now wins over an inherited `GH_TOKEN`, as in the other cos-gh callers.

## 0.2.1

- `cos board --all` prints every chief's board on this machine: one `== <chief> (<ledger dir>)` section per ledger beside `$LEDGER_DIR` (else under `~/.local/state/cos`), each read from its `pr-state.json` with no GitHub call and no write. A ledger with no open task prints `no open tasks`; one with no snapshot (heartbeat older than 0.2.0, or not running) prints one line pointing to `--live`. `cos board --all --live` refreshes every ledger's snapshot first. Plain `cos board` is unchanged.

## 0.2.0

One poller. The heartbeat computes each PR's state; leads sleep until their PR needs them; the chief reads a snapshot.

For chiefs:
- `cos board` reads `$LEDGER_DIR/pr-state.json`, the snapshot the heartbeat writes each cycle, with no GitHub call. Its first line is the snapshot's age. Tasks are grouped: needs the human, leads working, quiet, then since last look (merged, closed, reviewers re-requested in 24h). `cos board --live` reads GitHub first.
- `pr-state.json` carries `"schema": 1`; its fields are documented in the README for tools that read it.
- `cos pr <lead|number|PR url>` prints one PR's live state from one GraphQL call.
- Status is `cos board`. Never message a lead for status.
- The heartbeat wakes a lead with a `WAKE <flags> · PR #<n> @ <sha7>` message that carries the work (failed checks with job URLs and log tails, the base for a conflict, open threads, a `do:` line) when the flags conflict, ci-failed, changes-requested or review-threads change to something non-empty: once per (sha, flags, open threads, newest reviewer comment in each). A reviewer's answer in an open thread wakes the lead; its own reply does not; a PR conversation comment does not. It no longer waits for a PR to sit quiet two hours before sending a lead its events. A gone lead is resumed with the packet.
- The heartbeat re-requests a reviewer whose latest review commented or requested changes on an older head once every thread they opened is resolved: once per (sha, reviewer). New alert `rerequest:<lead>` when that call fails.
- `changes-requested` counts only a review on the current head; after a push the reviewer is re-requested instead.

For leads:
- Do not poll your PR: no pr-watch loop. Act on `WAKE` messages; run `cos pr "$LEDGER_AS"` when you need the state.
- Do not re-request reviewers; the heartbeat does.
- Reply to the chief only with `DONE:`, `FAILED:` or `QUESTION:`.

Old names and args keep working: `cos-heartbeat --board` is `cos board`.

Upgrading: on its first cycle the heartbeat wakes every lead whose PR has open flags, since no wake is recorded yet. Leads started before 0.2.0 still run their pr-watch loop; send each one: "cos 0.2.0: stop your pr-watch watcher; the heartbeat now wakes you with WAKE messages; run `cos prompt lead` and follow its Your PR section."
