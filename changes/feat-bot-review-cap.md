Review bots that answer each other's fixes no longer wake a lead without end.
Once bots opened review threads on more than three heads of a PR since a person last wrote on it, its lead is woken for no more of them.
A comment or review by a person other than the PR's author, a thread any person opens, a failed check, requested changes, a conflict, a moved base and the PR's end still wake it; what a person writes there starts the count over.
The author's own comments do neither, since a lead posts with that login.
`cos board` lists such a PR under needs the human, `cos queue` lists a task's as stalled, `cos watches` flags it, and `cos pr` says why.
`cos set <scope> bots <login>` counts an account as a review bot that GitHub types as a user.
