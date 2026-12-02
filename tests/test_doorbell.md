`tests/test_doorbell.py`: `cos doorbell` (`cos/bin/doorbell.py`) against a fake agy pane and Reason.
An idle chief with unread mail and an empty prompt gets `cos: you have mail.` and Enter;
in vim mode (`editorMode: vim`) Esc and `i` come first and Esc before Enter, and the line is submitted;
a half-typed human prompt (vim or not), a busy chief or no prompt on screen gets no key;
a turn starting or a human typing between the two checks gets no Enter;
the loop rings once for mail the turn reads, again only after `AGAIN_S` for mail left unread, and never with no mail or no recorded conversation.
A failed ring waits `AGAIN_S` too;
the conversation rejoins its PRs once Reason lists it, and only once (`claim.resumed`), and a WAKE it prints comes to the chief as Reason mail, sent again until a send succeeds;
the editor mode the launch names (`COS_AGY_EDITOR`) beats the user's settings.json either way.
agy draws its rules and an empty prompt's placeholder in grey (SGR 38;5;8): the placeholder reads as an empty prompt and is typed over, from the prompt row alone.
A Claude Code chief that asks the human its decisions (`chief.json`'s `asks`),
against the fake Claude Code pane of `tests/test_restart.py`,
a faked `review_queue.waiting` and `claim.owed`,
and a real question state file: idle with an empty prompt and a decision overdue,
it gets `cos: a decision waits on the human.` and Enter,
a line the hook calls untyped,
and never a Reason read;
a draft in its prompt, an open question (its registry reads `waiting`), something waiting on the chief, nothing past `COS_ASK_AFTER_MIN`, a decision asked already this session or a chief whose `chief.json` lacks `overdue` gets no key;
it rings again only after `COS_BELL_MIN` minutes, at the next minute's read after a ring a draft stopped, and at once for a newly overdue decision;
with five overdue it rings for the first 4, the batch the turn offers, and at once for the fifth once those are asked;
a ring a draft stopped, before or after its typing, logs a reason with no word of the draft;
a read that raises costs that minute's ring, logged, not the doorbell;
and it reads the decisions once a minute, not each step.
