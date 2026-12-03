`cos teammate ask --thread`, `cos teammate tidy` and `cos teammates --report` skip a `requests.jsonl` line that holds no JSON object, such as a record a killed ask cut short, as `cos evidence` does.
Before, such a line made `--thread` raise, `tidy` exit 1 on every run until the line was removed, and `--report` drop that teammate, or every teammate on a `null` line.
`--report` counts those lines in a new `skipped` field on the teammate's row, so a damaged log is visible.
