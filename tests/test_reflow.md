`tests/test_reflow.py`: `scripts/reflow.py` on a temp file: wrapped prose and list items (nested, and a two-digit ordered marker) rewritten to one sentence per line,
with no split inside inline code or a link or after `e.g.`,
a sentence that starts lowercase split off,
a bold label kept with its first sentence,
a sentence over 300 characters broken after its outermost semicolons and then commas and never inside inline code,
and a heading,
a table,
fenced code and code indented by spaces or a tab,
a tab-indented paragraph kept in its list item,
an HTML block,
a block quote and a link reference definition left alone;
a second run changing nothing;
`--check` exiting 1, naming the file and leaving it unchanged.
