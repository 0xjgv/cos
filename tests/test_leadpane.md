`tests/test_leadpane.py`: `cos/bin/leadpane.py` on recorded `session.view` snapshots (`tests/leadpane_views.json`: a throwaway playground after real rex-agents launches with a fake harness) through a fake `rex` that sizes each pane from its rect and a window size: the first lead creating the playground (`--new-session <ledger>-leads`) while the chief's own session has room;
leads 2..N `--with` the first while every pane of the grid stays at least 80x24, at 281x71 (six a tab) and 200x55 (four a tab), and the next a new tab;
the first tab with room taken, two tabs in;
a tab's size from its own sized panes first (a wide tab never sizes a narrow one),
else another playground tab's,
else the caller's own tab's (`REX_BLOCK`: 218x71 takes a second lead beside the first),
else none (a new tab: no caller pane, a caller tab too small, unsized, sized in one pane of two (a zoomed pane would scale past the tab), read in part or unreadable),
a tab with a pane Rex cannot size taking no lead (never sized by a wider tab or the caller's);
a size read from part of a tab a lower bound (243 columns refuse a third column, 246 take it);
a tab rearranged out of plain-stack columns taking no lead;
a valid Rex label for any ledger name (`team.alpha`), `cos-cos-leads` unchanged;
leads a shell started (rex-agents' owner `-`) sharing a tab;
an unreadable playground layout a `leadpane.Error`, not a traceback;
a tab holding a shell, another conversation's worker, a `--group` worker (but not a lead named `group`) or a floating pane taking no lead;
nothing ever placed in the chief's tab (no `--session`, `--block` or `--tab`);
a husk about to close not counted and never the anchor;
a resume given the same flags (`--with` a lead with room, else `--new-session`), refused before execute runs when `rex-agents resume --help` lacks them, and rex-agents' worker record left untouched;
and `run` evening out a dragged tab's borders once a pane opened in it (`session.resize_pane`), with no resize when none opened (a failed husk close included), for an even tab or for a new one.
