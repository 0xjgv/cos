`tests/test_twice.py`: a cos command run twice, killed and run again, or retried with its key, on a scratch machine (`tests/lab.py`), and an install over v0.19.0.
The machine is a temp home with this checkout's `cos` and `ledger` on PATH, a repo, a ledger and stubs of `gh`, `rex`, `rex-agents`, `reason-network`, `launchctl`, `claude` and the rest, each keeping its state in files.
`Lab.snap` is what the machine holds: each file and link under the home, a ledger's events, the rows of `wakes.db`, the repo's worktrees and branches, and the stubs' state, with times, random ids and the machine's own path left out.
An audit hook in every Python process of a run numbers each change it makes under the home and each stub it calls,
and `Lab.run(kill=n)` SIGKILLs the run's process group at number n,
before the change (an open that truncates first leaves its file empty),
so a new write in a command is covered with no new test.
A write by Bash redirection, by git or by uv is no kill point of its own.
A case killed at each change prepares its machine once: `Lab.save` keeps it and `Lab.restore` puts it back, at the same path, before each kill.

- `Converge`: `machine --write`,
  `chief --version`,
  `memory migrate`,
  `start`,
  `teammate new`,
  `terms --hook`,
  `set`,
  `watch`,
  `unwatch`,
  the hook at a session's start and end,
  `close`,
  `revive`,
  `leftovers --remove`,
  `board --delta`,
  and on macOS `install-launchd` on a new machine and one with an older job,
  with and without `--refresh`: a second run changes nothing and makes no outside call that changes something,
  or the case fails naming the command and the first path or call.
  A second `cos chief` or `cos asker` is refused while the first runs, and `cos chief --version` makes no folder.
- `KilledStart`: `start`, killed at each change and run again, ends as one clean run does; a rerun of `start` leaves a task no launch recorded as it was.
  If the launch succeeded but the process died before recording it, rerunning `start` under a different build of the same version records the earlier build and terms digest without launching twice.
- `Killed`: `leftovers --remove` and `install-launchd`, killed at each change and run again, end as one clean run does.
- `Once`: `tell`,
  `flag`,
  `handoff` and `promises --auto` file one record and ring the chief once when run twice,
  when Reason was down for the first run (from the retry, else from the next `cos watchdog --auto`),
  and when killed at each change and retried,
  where a kill between Reason taking the message and the ledger saying so may send it twice;
  other words, or the same once their item is answered, are a new `tell`;
  `ledger ask --key`, `ledger request --key`, `ledger answer`, `ack`, `wakes` and `watchdog --auto` add nothing the second time;
  a flag found by its key rings with the words it holds, a hand-off its chief already has rings no one, whatever else is asked on it, and one whose board cannot be read says so and exits 1.
- `Launchd` (macOS): a job launchd will not let go, cos's own or a retired one, keeps its file and is named with exit 1 until it goes;
  a refresh restarts `cos serve` unless `serve.lock` names the running pid and this build;
  an install that cannot write the job's file leaves the job running,
  a file that is a link is written where it points and nowhere else,
  in a folder cos may not write too,
  a file in another letter case is the job's own,
  a retired job is stopped by the label its file names,
  and six installs at once leave one whole file and its job.
- `Leftovers`: the listing writes nothing, mtimes included;
  `--remove` deletes one file of each name older versions wrote,
  and the wheels older than this cos while its own is there,
  and nothing else: not another hand's file under a name like one of them,
  a file in a linked folder,
  a link,
  a folder,
  a file whose writer holds its lock,
  or the lock beside it,
  a file of a folder that is no ledger,
  or a record,
  each `kept` with its reason,
  and never the token a `chief.lock` holds;
  it reads the machine's state root, not the folder of the ledger it is given;
  a dead skill link goes only when it points into an installed cos's skill of its own name;
  a path with a newline, a quote, an escape or a byte that is not UTF-8 (a folder name on Linux, a link's target on macOS too) is handled as its bytes and printed escaped;
  a removal or a read that fails is named with its cause, exits 1 and stops no other, and a ledger that cannot be read is named;
  the worktree and branch of a closed task are counted and kept;
  six runs at once leave what one does.
- `Upgrade` (needs `uv`): a machine v0.19.0's own wheel installed and its own commands used, with this tree's `install.sh` run over it, ends as a fresh install of this tree once `cos leftovers --remove` ran, and before it differs only by files v0.19.0 left;
  a second install changes nothing, and one killed at each change and run again ends as one clean run does.
  v0.19.0 is built from its commit, so the test needs the repo's history and tags.
- `UpdateMain` (needs `uv`): `cos update main`, run in a directory that is no checkout, on a machine one commit behind a local repo made of this tree (`COS_SOURCE`).
  It ends at the head's `cos version` with `cos serve` restarted (macOS), the skills linked and no clone left, and a second run builds and installs nothing, says so, puts back a missing skill link and still refreshes and lists leftovers;
  a clone, build, install or refresh that fails exits 1 naming the step and the cause, the first three with the old cos still there;
  from a pane with its own `SSH_AUTH_SOCK`, an installed LaunchDaemon is restarted with no admin line and no such variable staged;
  the asker line is printed for each ledger whose chief runs and whose asker does not, one with no event yet included, as one line even for a directory whose name holds a control character, no pane, session or message is started, and the line run by hand starts an asker on the chief's account.
- `UpdateMainKilled` (needs `uv`): killed in the build and at each change it makes to the machine, then run again, it ends as one clean run does.
