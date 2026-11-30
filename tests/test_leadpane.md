`tests/test_leadpane.py`: `cos/bin/leadpane.py` on recorded `session.view` snapshots (`tests/leadpane_views.json`: a throwaway playground after real rex-agents launches with a fake harness) through a fake `rex` that sizes each pane from its rect and a window size: the first lead creating the playground (`--new-session <ledger>-leads`) while the chief's own session has room;
leads 2..N `--with` the first while every pane of the grid stays at least 80x24, at 281x71 (six a tab) and 200x55 (four a tab), and the next a new tab;
the first tab with room taken, two tabs in;
a size from any pane of the playground a client sized, else from the caller's `REX_BLOCK` window, else none (a new tab), a pane Rex cannot size skipped;
an unreadable playground layout a `leadpane.Error`, not a traceback;
a tab holding a shell, another conversation's worker or a floating pane taking no lead;
nothing ever placed in the chief's tab (no `--session`, `--block` or `--tab`);
a husk about to close not counted and never the anchor;
a resume's rex-agents record rewritten to the same rule (older beside-the-parent, `--tab` and `--with` records alike), its conversation kept, written 0600 with no temp file left, and no record written when there is none;
and `run` evening out a dragged tab's borders after the open (`session.resize_pane`), with no resize for an even tab or a new one.
