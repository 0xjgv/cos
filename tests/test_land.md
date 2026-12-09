`tests/test_land.py`: `cos land` (`cos/bin/land.py`, run as `cos` runs it, under its shebang's `python3`) against a bare remote in a temp dir,
enrolled by a `machine.json` written by the test with a `file://` remote (`GIT_ALLOW_PROTOCOL=file`) and this machine as the orchestrator,
a temp state root holding the land ledger `cos-cos`,
the worktree's own ledger through a `ledger` shim,
the fixture `ps` so `ledger decide` takes the human's approval,
`gh` stubbed (`prs-<branch>.json` is what `gh pr list --head <branch>` shows, `gh-fails` fails it) and `COS_GH_BIN` naming that stub,
so `cos-gh` runs it whatever the caller's environment names,
`reason-network` stubbed (each pop-up's text in `sent`, and the ledger's last event as it went in `sent-after`),
and `git` as itself but for a push while `before-push` exists,
which that script precedes once,
as another session moving the remote between the lander's last read and its push.
Every git the fixture runs has `git_env`'s environment: no variable that aims git at another repo,
index,
object store,
namespace or config (`GIT_DIR`, `GIT_CONFIG*` and the rest of `SELECTORS`),
a global config file of the fixture's own (`GIT_CONFIG_GLOBAL`) with no system config (`GIT_CONFIG_NOSYSTEM=1`),
and `GIT_ALLOW_PROTOCOL=file`;
the land fixtures of `test_board`, `test_change`, `test_cli`, `test_durable_poller`, `test_terms` and `test_verify` import it.
Each class runs as a unit of its own.

Done criteria:
- Nothing lands unless enrolled, and only the cos repo enrolls: `test_with_no_valid_entry_or_off_the_orchestrator_a_pass_refuses_and_pushes_nothing` (no entry, another key, a short entry, another machine: exit 2, no clone made, main and the ledger unchanged);
  `test_cli.LandOptInTests` holds the opt-in's refusals, every other write keeping `land_repos` and `--off` under the land lock.
- An approved head lands as the pass says: `test_an_approved_head_lands_as_l_onto_b_checked_then_recorded_then_popped_up` reads main (L),
  L's parents (B, H),
  the remote's post-receive log (the check's record there and no `land_` field yet as the push lands),
  the record in the lander's store (`checks/0/<L>.json`: L, B, a pass of the entry's check),
  the task's `land_<q>` (`landed H B L`),
  the pop-up stub's view of the ledger (its last event the `land_<q>` write) and `told_<q>` (the value told),
  and L's author,
  committer and message (title as of q and the three trailers).
  `test_ls_message_takes_the_title_as_of_the_approval_and_the_task_id_once_it_was_cleared`: a title cleared before q gives L the task id as its message, and one set after q is not read.
- The default branch is never rewritten and L lands only onto B: `test_the_lease_refuses_main_moved_unrelated_moved_onto_the_heads_history_or_deleted_before_the_push`,
  `.cos/evidence/lease-probe.out`'s cases right before the push,
  each leaving the remote as the other session left it and no outcome,
  then main back at B lands.
- A killed run is completed or repeated: `test_a_pass_killed_once_l_is_built_is_repeated_by_the_next`,
  `test_a_pass_killed_during_its_check_leaves_it_running_and_the_next_kills_it_by_its_group`,
  `test_a_pass_killed_after_its_push_records_landed_at_the_next`,
  `test_a_pass_killed_after_its_push_records_landed_at_the_next_once_the_task_is_closed_too` (the task done before the next pass: `landed H #0` and its pop-up, while a dropped task's approval at a head not in main is neither checked nor recorded),
  `test_a_pass_killed_after_its_push_records_landed_at_the_next_once_the_tasks_pr_changed_and_it_closed` (the task's `pr` set to a PR and the task done before the next pass: `landed H #0` on that q and its pop-up, bound to the key the decision recorded),
  `test_a_pass_killed_after_its_outcome_pops_it_up_at_the_next_once_the_tasks_pr_changed_and_it_closed` (`COS_LAND_KILL_AT` at `built`, `check`, `pushed` and `recorded`: one L on main, one outcome, one pop-up),
  `test_a_recorded_check_of_another_identity_is_left_alone_and_named_and_an_unreleased_one_removed` (a live process with another start time and a dead pid left alone with their checkouts and named; a record with no leader has its checkout, a worktree of the clone in `work/`, removed),
  and `test_recovery_deletes_only_a_checkout_it_made_and_signals_only_a_group_its_leader_heads` (a record with no leader naming the ledger's own directory, an unregistered directory in `work/` and a symlink there to the ledger are each left and named;
  a live leader with its recorded start whose recorded group is another live process's is signalled not at all, and its checkout stays).
- The lander checks L itself: `test_the_check_runs_in_a_fresh_checkout_of_l_in_its_own_group_without_tokens` (a checkout under `work/` at L, removed after, its own group, stdin at EOF, no `GH_TOKEN`, `GITHUB_TOKEN`, `SSH_AUTH_SOCK` or `GIT_ASKPASS`),
  `test_a_check_that_fails_or_runs_past_its_bound_is_failed_check_and_lands_nothing` (`exit 3`, and `sleep 30` past `COS_LAND_CHECK_MIN=0.02`),
  `test_a_check_that_exits_0_but_leaves_l_altered_is_failed_check_altered_and_lands_nothing` (a check that checks out L's first parent, and one that edits a tracked file, each exiting 0: `failed:check:altered H B L #0`, its pop-up, main at B),
  `test_a_failed_check_whose_outcome_write_failed_is_written_by_the_next_pass_with_no_rerun` (a red check whose outcome's `ledger set` fails once is recorded `failed:check:exit-1 H B L #0` by the next pass, the check run once, and `cos verify`'s store never made),
  `test_a_check_bound_that_is_no_finite_positive_number_stops_the_pass_before_any_decision` (`nan`, `inf`, `1e400`, `1e307`, whose seconds overflow, `0`, `-1` and `soon` stop the pass with one line before any check, write or pop-up),
  and the killed-check case above,
  where the test takes the land lock while the orphaned check runs;
  a check whose leader's start `ps -o lstart=` cannot read is never released: `test_a_check_whose_leaders_start_ps_cannot_read_never_runs_and_waits_with_no_outcome` (the leader killed, the check never run, no record, outcome, pop-up, checkout or `attempt.json` left, then the next pass lands);
  `test_verify.RunAt` holds the leader that leaves a child.
- `cos land` only wakes and prints: `test_cos_land_wakes_the_loop_and_prints_each_candidates_state_and_does_nothing_else` (one line per candidate, `wake` touched, no check, main and the ledger unchanged);
  it calls each state unknown until a pass fetches the remote's main, with no clone and with a main tip the clone lacks that holds the head, then the outcome the next pass records: `test_cos_land_calls_each_state_unknown_until_a_pass_fetches_the_remotes_main`;
  `--retry` is the human's and releases exactly its failure: `test_one_decisions_failure_and_retry_never_touch_anothers`,
  and `test_a_retry_that_read_an_earlier_failure_never_releases_a_later_one` (a retry whose `ledger show` is the read from before an earlier retry, whose failure since came back as `#1`, is refused and leaves that failure);
  `test_serve` holds the loop.
- Each refusal refuses only what it identifies: a fork's PR with the same branch name does not refuse (`test_a_pr_with_the_branch_as_its_head_refuses_the_change_and_a_forks_pr_does_not`),
  and url rules that do not prefix the remote do not stop the pass (`test_an_insteadof_or_pushinsteadof_rule_matching_the_remote_stops_the_pass_and_others_do_not`).
- A land change reads through the one reader: `test_change.LandRead` (`tests/test_change.md`) and `test_durable_poller.LandReadTests`.
- Every claim is bound to the task `ledger show` returns and to a decision in its history: `test_a_read_takes_a_key_only_as_its_tasks_own_pr` (the task's own key reads `OPEN`, the same task under `main...main` reads nothing, naming why);
  `test_a_land_field_on_no_approval_never_reads_as_cos_lands_merge` (a `land_999` holding `landed <tip> B L #0` on a task whose tip another session pushed to main reads `MERGED` with no `merged_at` or `merged_by`);
  `test_an_outcome_on_no_approval_of_its_task_is_never_popped_up_or_retried` (a `land_999` on a PR's task, a `land_<q>` whose q is no decision and one whose head is not its decision's are neither popped up nor marked told, each named, and `--retry` finds no failure in them).
- Direct land stays cos-only: `test_terms.RenderTests.test_no_terms_name_cos_land_for_a_repo_machine_json_does_not_enroll`.
- No test touches a real ledger, restate-server, launchctl, GitHub or the cos repo's origin: every remote is `remote.git` in the temp dir, `COS_RESTATE_*` point at a closed port and `gh` and `reason-network` are stubs.
  `test_a_gh_the_callers_environment_names_never_replaces_the_stub` runs a pass under a caller whose `COS_GH_BIN` names a gh that does not exist, and the stub's PR still refuses the change.
  `test_a_landing_leaves_the_repo_the_callers_git_dir_names_and_its_remote_as_they_were` runs the fixture and a landing pass under a caller whose `GIT_DIR` names a decoy repo with a remote of its own: the change lands, and every ref of the decoy and its remote, HEAD included, stays.
  `test_no_fixture_push_reaches_the_repo_the_callers_home_config_sends_origins_pushes_to` runs the decoy's setup, the fixture and a landing pass under a caller whose home's `.gitconfig` sets `remote.origin.pushurl` to a bare repo of its own: that repo holds no ref after.

The guarantee table:
- exactly once: `test_a_second_pass_lands_nothing_more_and_a_revert_of_l_leaves_it_landed` (a second pass and a pass after a revert of L land nothing more), the kill-point cases above, and the lease case; a human resetting main past L is not tested, as the table says it can land H again.
- approval order: `test_candidates_land_in_decision_order_each_onto_the_last` (q's order, not the tasks', each L on the last), `test_a_held_head_waits_while_a_later_approval_lands_then_lands_once_unheld`, and `test_an_after_waits_until_its_tasks_current_tip_is_in_main`.
- an answer per approval: the first landing case (outcome before pop-up), `test_a_pass_killed_after_its_outcome_pops_it_up_at_the_next_once_the_tasks_pr_changed_and_it_closed`, `test_a_retry_that_fails_the_same_way_pops_up_again_and_one_that_passes_lands`, and the `cos land` case for waiting reasons.
- withdrawal: `test_a_hold_during_the_check_stops_the_push_and_once_lifted_it_lands_on_the_recorded_pass` (held at the final read; once lifted it lands on the recorded pass at L, the check not run again);
  a `land_<q>` written during the check stops the push, with no pop-up: `test_a_land_field_written_during_the_check_stops_the_push`;
  every outcome is written with `ledger set --if` on each field of the task's row the pass read,
  so a hold set or the task dropped before the outcome write leaves `land_<q>` unset: `test_a_hold_or_a_drop_during_a_failing_check_writes_no_outcome_and_the_next_pass_decides` (a failing check that holds one change's head and drops the other's task: no outcome or pop-up,
  then the held one waits,
  and once unheld the next pass records `failed:check:exit-1 H B L #0` from the recorded fail,
  the check not run again);
  the task's row is read after GitHub's answer, so a hold set while the gate waits on `gh` stops the push: `test_the_final_read_of_the_task_comes_after_githubs_so_a_hold_set_meanwhile_stops_the_push`;
  a pass at L in `cos verify`'s store, as a `cos verify` run at L leaves it, is never taken: `test_a_pass_in_cos_verifys_store_at_l_is_never_taken_and_l_is_checked_itself` (the check runs again at L before the push).
- head pushed after approval: `test_a_moved_branch_tip_supersedes_and_the_decision_stays_spent` (never checked, and spent once the branch is back at H),
  `test_a_push_to_the_branch_during_the_check_supersedes_at_the_final_read` and `test_a_branch_force_pushed_to_an_unrelated_commit_during_the_check_supersedes_at_the_final_read`;
  a push completing between the final read and the push is the table's one weaker case and has no test;
  an outcome the pass observes (`landed` by ancestry, `superseded`, `refused:pr`) is written on the row the pass read,
  so a task dropped meanwhile gets none: `test_a_task_dropped_during_the_first_github_read_gets_no_outcome` (`land_<q> not written`, the ledger's `condition_failed`, and no outcome at the next pass either);
  limits under #5922, with no test: such an outcome, at the pass's first read or its final one, is written from that read of the remote and GitHub, so a head another session lands on main after it (during a `gh` read, say) may be recorded `superseded` or `refused:pr`, not `landed`;
  the final read stops the pass when its advertisement shows main moved from B,
  before any GitHub read or outcome,
  and the next pass records a head landed meanwhile `landed`: `test_main_moved_onto_the_head_during_the_check_writes_no_outcome_and_the_next_pass_records_landed` (the branch pushed on: no `superseded`) and `test_main_moved_onto_the_head_and_a_pr_of_its_branch_opened_during_the_check_write_no_refused_pr` (the branch still at H: no `refused:pr`);
  the push's lease refuses a main moved after that read (the lease case), and the next pass decides;
  the pass reads the ledger before the remote, so main moved onto H and back to B after the pass's first `ls-remote`, then H approved, writes no `landed`: `test_main_reset_from_a_head_to_b_before_its_approval_writes_no_landed` (the next pass lands H as L onto B).
- carried work: `test_work_carried_by_another_change_lands_with_it_and_its_own_approval_reads_landed`.
- rename or delete of main: `test_a_remote_head_naming_another_branch_stops_the_pass` (an unborn and an existing other HEAD branch stop the pass before any check) and the lease case's deleted main.
- a killed run: the kill-point and recovery cases above.
- one transport per change: `test_a_pr_with_the_branch_as_its_head_refuses_the_change_and_a_forks_pr_does_not`,
  `test_a_failed_gh_read_waits_with_no_outcome`,
  `test_a_pr_of_the_branch_opened_during_the_check_refuses_the_change_at_the_final_read` (`refused:pr H #0`, nothing pushed),
  `test_a_pr_of_the_branch_opened_during_the_final_remote_read_refuses_the_change` (the final gate reads the remote before GitHub, so a PR opened during that read refuses the change: `refused:pr H #0`, nothing pushed),
  `test_a_pr_list_that_may_miss_a_pr_or_types_no_fork_flag_waits_with_no_outcome` (a row with no `isCrossRepository`, one holding the string `"false"`, and 1000 newer fork rows before the branch's own, which the stub cuts at the `--limit` asked for, each wait with no outcome; 999 fork rows land),
  and `test_a_row_that_shows_a_same_repo_pr_refuses_the_change_whatever_the_other_rows_hold` (`isCrossRepository: false` beside rows with no flag, a string flag and a non-object, and as the last of 1000 rows: `refused:pr H #0` for each).
- typed events, dropped: `test_a_land_field_another_session_writes_holds_that_decision_alone`.

The review's 9 findings:
1. A squash merge, then a revert: `test_a_pr_with_the_branch_as_its_head_refuses_the_change_and_a_forks_pr_does_not` (any PR, any state, whose head is the branch refuses).
2. A vote on another destination: `test_a_decision_on_another_key_or_base_and_a_task_on_another_change_are_no_candidates` (a decision under another base or repo; a task whose key names another base, repo, ledger or task).
3. A source push before the push to main: `test_a_push_to_the_branch_during_the_check_supersedes_at_the_final_read` and `test_a_moved_branch_tip_supersedes_and_the_decision_stays_spent`;
   a branch pushed to H and H approved after the pass's first `ls-remote` is not seen by that pass, which read the ledger first: `test_a_head_pushed_and_approved_after_the_pass_read_the_ledger_waits_for_the_next_pass` (the pass names no such approval, then the next lands H).
4. One slot turning a failure into a retry: `test_one_decisions_failure_and_retry_never_touch_anothers` (a's failure,
   b's landing,
   a retry from an agent refused,
   b with no failure refused,
   a's retry leaving b's fields as they were) and `test_a_retry_that_fails_the_same_way_pops_up_again_and_one_that_passes_lands`.
5. Fetch and push to different repos: `test_an_insteadof_or_pushinsteadof_rule_matching_the_remote_stops_the_pass_and_others_do_not` (and `cos land` prints the reason and no state),
   `test_a_pushinsteadof_rule_added_during_the_check_stops_the_push` (a rule the check adds, sending the push to a second bare remote: the pass stops before the push, both remotes keep B, no outcome),
   `test_a_remote_git_config_names_by_the_remotes_url_stops_the_pass_and_nothing_is_pushed_anywhere` (a remote named by the enrolled URL, its `pushurl` a second bare remote: the pass stops, both remotes keep B, no outcome or pop-up),
   while a remote whose name only begins with the enrolled URL (`<url>.backup`) stops nothing: `test_a_remote_whose_name_only_begins_with_the_remotes_url_never_stops_the_pass`,
   and `test_a_remote_head_naming_another_branch_stops_the_pass`,
   where `cos land` and `change.py read` of the key then show no state and name why.
6. An old head closing newer work: `test_an_after_waits_until_its_tasks_current_tip_is_in_main` (a task whose approved head landed but whose tip moved on does not end another's `after=`);
   the reader's `MERGED` is `test_change.LandRead`'s `test_a_compare_key_reads_merged_only_once_its_branchs_current_tip_is_in_main`.
7. `after=` and `--off` at the final read: `test_an_after_set_during_the_check_stops_the_push_until_its_task_is_done`,
   `test_land_repos_changed_during_the_check_stops_the_pass`,
   `test_this_machine_no_longer_the_orchestrator_during_the_check_stops_the_pass` and `test_off_and_a_second_pass_during_a_pass_are_refused_by_its_land_lock`;
   `test_a_row_entry_or_orchestrator_change_during_the_check_writes_no_outcome_for_a_pr_the_final_read_finds` (a check that opens a PR of the branch and drops the task,
   holds H,
   sets `after=`,
   writes `land_<q>`,
   points `pr` at another branch,
   removes `land_repos` or names another orchestrator: no outcome,
   no pop-up,
   main at B);
   `test_a_pass_whose_entry_or_orchestrator_changed_before_it_took_the_land_lock_touches_nothing` runs `run_pass` with the entry `main` read while `machine.json` holds no entry or names another orchestrator: it stops before recovery,
   pop-ups and candidates (no superseded written, no pop-up sent, no clone made).
8. One missing branch stranding the rest: `test_one_missing_branch_waits_while_the_others_land`.
9. A checkout removed under a live check: `test_a_pass_killed_during_its_check_leaves_it_running_and_the_next_kills_it_by_its_group` and `test_a_recorded_check_of_another_identity_is_left_alone_and_named_and_an_unreleased_one_removed`.

Also: `test_a_head_that_conflicts_with_main_is_failed_conflict_naming_its_paths` (`failed:conflict:a.txt,b%20c.txt H B #0`, a path's space escaped).
One unmergeable approval never stops the pass: `test_a_head_git_cannot_merge_onto_main_is_its_own_failed_conflict_and_the_next_approval_lands` (an orphan branch approved first is `failed:conflict:git:<git's error, quoted> H B #0`, its pop-up names git's error, and the next approval lands);
a merge-tree failure while main itself cannot be read still stops it, with no outcome: `test_a_merge_tree_failure_with_main_unreadable_stops_the_pass_with_no_outcome`;
so does any merge-tree failure that is neither a conflict nor unrelated histories,
with main and both heads readable: `test_a_merge_tree_failure_that_names_no_conflict_or_unrelated_history_stops_the_pass_with_no_outcome` (a full disk: no outcome on either approval, no pop-up, then both land once git merges again).
A conflict git's merge names no path for is a conflict all the same: `test_a_conflict_git_names_no_path_for_is_failed_conflict_with_its_message_and_the_next_approval_lands` (main splits `dir/` evenly between `x/` and `y/` while H adds `dir/c`: `failed:conflict:git:<CONFLICT (directory rename split): ..., quoted> H B #0`,
its pop-up naming git's message,
and the next approval lands).
A git that cannot say whether a head is in main (`merge-base --is-ancestor` exiting 128) or whether the clone holds a commit (`cat-file` exiting 128) stops the pass with git's error, no outcome written and nothing pushed: `test_a_git_that_cannot_say_whether_a_head_is_in_main_or_held_stops_the_pass`.

Round 5's blockers (`.cos/evidence/reviewer-r5-e9562d34.md`):
1. The final gate contradicting its own advertisement: `test_main_moved_onto_the_head_during_the_check_writes_no_outcome_and_the_next_pass_records_landed` and `test_main_moved_onto_the_head_and_a_pr_of_its_branch_opened_during_the_check_write_no_refused_pr` (main at H in the final advertisement stops the pass with no `superseded` or `refused:pr`,
   then `landed H #0`).
2. Declined: another process publishing the exact L before the push, so `git push` reports `= [up to date]` and the lander records its own `landed H B L`.
   L exists only in the lander's own clone, built under its lock, so in a normal run no other process holds it.
3. An approval spent before its branch first reaches H: `test_an_approved_head_its_branch_has_not_reached_waits_with_no_outcome_and_lands_once_pushed` (`ledger decide --sha H` with the remote's branch at H^ waits with `H is not fetched`;
   a check that puts the branch back at H^ once the clone holds H waits at the final read and at the next pass with `its branch is at <H^>, behind <H>`;
   no outcome or pop-up, then H pushed lands).
   A tip moved off H still supersedes: the head-pushed-after-approval cases above, the branch moved past H or force-pushed to an unrelated commit.
   Limit, with no test: a branch force-pushed off H to a commit that does not hold it, before the clone ever fetched H, waits with `H is not fetched`, since the clone cannot tell which way it moved.
4. Condition 4 missing a closed candidate's state: `test_a_done_tasks_approval_in_main_reopened_after_the_board_read_gets_no_landed_from_that_pass` (reopened after the board read: no `landed`, the ledger's `condition_failed`, no pop-up, then `landed H #0`).
