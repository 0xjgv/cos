`tests/test_doorbell.py`: `cos doorbell` (`cos/bin/doorbell.py`) against a fake agy pane and Reason.
An idle chief with unread mail and an empty prompt gets `cos: you have mail.` and Enter;
in vim mode (`editorMode: vim`) Esc and `i` come first and Esc before Enter, and the line is submitted;
a half-typed human prompt (vim or not), a busy chief or no prompt on screen gets no key;
a turn starting or a human typing between the two checks gets no Enter;
the loop rings once for mail the turn reads, again only after `AGAIN_S` for mail left unread, and never with no mail or no recorded conversation.
A failed ring waits `AGAIN_S` too, and its log line quotes no word of a draft in the prompt;
the conversation rejoins its PRs once Reason lists it, and only once (`claim.resumed`), and a WAKE it prints comes to the chief as Reason mail, sent again until a send succeeds;
the editor mode the launch names (`COS_AGY_EDITOR`) beats the user's settings.json either way.
agy draws its rules and an empty prompt's placeholder in grey (SGR 38;5;8): the placeholder reads as an empty prompt and is typed over, from the prompt row alone.
