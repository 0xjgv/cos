The chief is the only router of questions: a lead sends every question to it, one that comes up while the human steers it in its pane included, and the chief answers what it can and files only the rest with `ledger ask <lead> --to human --option …`, its pick first.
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
