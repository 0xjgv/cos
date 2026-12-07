`cos chief` opens the asker on the chief's own Claude Code account, whatever `asker.json` records, and an asker still running on another account is stopped and reopened there, with one line naming both accounts.
A question the stopped asker was showing is asked again by the new one.
The account `cos chief` is started on decides the chief's too: with the last chief's conversation on another account,
it starts a new chief on the caller's account and prints the line that resumes the old one there,
where it used to resume it on the old account and drop the caller's `CLAUDE_CONFIG_DIR`.
A reopen line for a chief on the default account now unsets `CLAUDE_CONFIG_DIR` (`env -u CLAUDE_CONFIG_DIR`), so it resumes there from a shell on another account.
To reopen a dead asker by hand, use `chief.json`'s `config`, not `asker.json`'s.
