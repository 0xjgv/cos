`cos claim-hook` now subscribes a push on any line of a multi-line Bash command: after a heredoc, a comment or a backslash-newline.
It read a newline as a space and failed on an apostrophe in a heredoc body, so a session that pushed that way never joined its PR and got no WAKE: 12 of 85 push commands in one week of transcripts, three of them leads' pushes to open PRs.
