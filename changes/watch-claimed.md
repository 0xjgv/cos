`cos decide watch:ready:<o/r#n>` no longer merges a PR an open ledger task holds: it reads every ledger for the PRs their open tasks hold, so that PR is decided only through its ledger item, behind the verify and rules gates.
It refuses a `watch:ready:` id while a ledger cannot be read, naming that ledger.
