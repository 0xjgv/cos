`tests/test_two_chiefs.py`: two chiefs for one repo, a property over 12 seeded races.
Each race starts two chiefs, in either order, on `cos-repo` and `cos-repo.second` (a second chief's `LEDGER_DIR`), each recorded as `cos chief` records it, and each starts one to three leads named from x, y and z, so the two ledgers share task names.
Leads file `QUESTION:` and `DONE:` items to `driver` in their own ledger, and half get a refused auto-close item placed where `deliver.lead_task` finds the task by its PR and lead conversation.
In a shuffled order, each live chief takes turns acting on every open item its own ledger's inbox shows; one chief may be gone.
Every item a lead or cos filed is then answered exactly once, by the chief that started its lead, and an item whose chief is gone by no one.
The real `ledger` runs in process and, for `deliver`, from a PATH stub, and `XDG_STATE_HOME` is the test's own, so no rex-agents record of the machine is read.
A second case writes the records an earlier cos's agy chief on `cos-repo` and Codex chief on `cos-repo.codex` left, each live, and checks that `review_queue.chief_conversations` (which `cos decide` sends a task-less answer to) names each ledger's own chief only, with its process's pid and start.
A third writes an agy and a Codex chief's records, live with no conversation yet (`conv: null`, `previous` set), as before their first prompt, and checks that `review_queue.chief_conversations` names none and `send_chief` addresses no one, the conversation before it included.
