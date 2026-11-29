Parallel PRs no longer collide in `README.md`, `AGENTS.md` and `CHANGELOG.md`.
A PR adds its changelog entry as its own file, `changes/<slug>.md`, instead of editing `CHANGELOG.md`; at release, `sh scripts/changelog.sh X.Y.Z` folds the entries into `## X.Y.Z`, newest first, and `make release` refuses while one is left.
Each test file's description moved from `AGENTS.md` to the `tests/<stem>.md` beside it.
`README.md`, `AGENTS.md`, `tests/*.md` and `changes/*.md` hold one sentence per line, a sentence over 300 characters broken again at its semicolons or commas, and `make test` fails on a file that does not (`python3.13 scripts/reflow.py <file>` rewrites it).
Before, 86 of the last 150 non-merge commits on main touched one of the three files, and `AGENTS.md` was 45 lines and 61 KB with one line of 8,692 characters, so git could not merge two edits to one paragraph.
