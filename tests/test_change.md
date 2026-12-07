`tests/test_change.py`: a change's key and state, pure, with no `gh` and no Restate.
`prstate.change_key` and `change_ref`, the one parser of a change's key: a PR URL in each spelling a caller takes (capitals, a trailing `/`, a query, a fragment, one holding another PR's URL, a sub-path, a leading zero) has one key, owner and repo in lowercase, with its parts;
a compare key (`https://github.com/<owner>/<repo>/compare/<base>...<branch>#<ledger>/<task>`) is its own key, base and branch keeping their case, with its six parts.
Both refuse a value that is no string, `http`, no scheme, a trailing space, PR 0, eleven digits, an owner with a dot, a `.` or `..` segment anywhere (`%2E%2e` too), and an issue, tree or GitLab URL.
They refuse a compare key that is not canonical (owner or repo in capitals), has no fragment or more after it, or names a task or ledger outside the ledger's names.
They refuse a base or branch with `..`, `//`, a leading or trailing `/` or `.`, or a character outside `[A-Za-z0-9._/-]`.
