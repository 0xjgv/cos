---
name: handoff
description: Hand a change you found in this session to the repo's chief of staff as a brief, so a cos lead builds it. Use when the human asks you to send work to the chief, or a change you found is bigger than one reversible file. Run `cos handoff --where <name>` first.
---

# Hand off to the chief

You are a thread: a session the human opened outside any cos lead. The repo may have a chief of staff, which starts a lead for each brief it gets. `cos handoff` files your brief with that chief. Go through the steps in order.

1. **Decide where the work happens.** The chief set this size rule. Do it here, in this session, when the change is one file, reversible, and `cos overlap <file>` from the repo prints nothing (exit 0). Everything else goes to a lead: a second file, a change you cannot undo (a data migration, a deleted record), or a file a lead already touches. A one-file reversible change costs more through a lead than done in place.

2. **Prove the gap.** Run something that shows the problem or the need: a failing test, a command and its output, a script. Get the folder first: `cos handoff --where <name>`, `<name>` a short slug for the change (`fix-tell-wrap`). It prints the brief's path, the evidence folder and the brief's template. A name whose brief exists is refused (exit 2), so you never write over another thread's brief: pick another name. Exit 3 means the repo has no ledger: go to step 6. Save each run in the evidence folder with a `README.md` that says what the run shows and the exact command to rerun it. Nothing you save in a scratchpad survives your session.

3. **Write the brief** at the printed path, in the template's shape: its four sections, each criterion with its `proof:`, each choice with its `default:` and `decides:`, and the `files:` line, then the `Questions:` line of step 7. The command checks the shape and prints each problem; fix them and run it again.

4. **Quote the human.** Put the human's own words that asked for this in the brief, quoted and unedited, under a heading of your choice. Mark which choices the human already settled.

5. **Send only when the human asked.** Run `cos handoff <brief path>` only after the human asked, in this thread, to hand this off. If they have not, show them the brief and ask. The command cannot check this; you carry the rule. Read its exit code:
   - 0, `filed ... rang its chief`: done; go to step 7.
   - 0, `... the next cos watchdog --auto pass that reads this ledger rings its chief`: the chief is offline and gets it when it is back. Go to step 7; do not build (step 6).
   - 0, `already open`: it was filed before. Nothing more to send.
   - 0, `already filed ... and done`: a brief of that name was handled before. Pick a new name with `--where` for new work.
   - 2: refused. Fix what it names (the brief's shape, a path outside the folder it names, no evidence folder) and run it again.
   - 3: no ledger. Go to step 6.
   - 1: the ledger refused a write, or its board cannot be read. Run it again once; if it fails again, tell the human, with the error.

6. **No ledger: build it here.** The repo has no chief, so you are the lead. Build the change in this session, with its tests. In your final report, name the lead gates you skipped: the other-model reviewer and `cos verify`.

   This step is for exit 3 only. On the waiting exit, never build here: leads work in this repo, and an edit from outside them is invisible to their overlap checks.

7. **Stay reachable.** The chief reads only the brief and the evidence, so the brief you send ends with a line `Questions: <this session's name or Reason address>, or <the evidence folder>`. Append every later answer to `answers.md` in the evidence folder, whether the human gave it here or you found it from a run, so the lead reads it without this session.
