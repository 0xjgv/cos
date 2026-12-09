The chief's terms (`cos/agents/cos.md`) drop from 5,973 to 3,199 words.
They keep each rule whose miss no command refuses and no output shows, but for a few the chief accepted cutting because a miss costs only tokens or practice quality (such as reading a brief with `cat`).
The descriptions of what cos does by itself (the poller, auto-close, revive) are shortened, and gone are the steps a refusal or output already prints (a brief's headings, `--why`, a retired model) and rules that no longer apply (the one-time `cos verify` rerun, the brief check's "step 3").
A live chief launched with the reload hook and `COS_TERMS` gets the new terms at its next restart or compaction, through `cos terms --hook`; an older one, at its next fresh launch.
`tests/test_terms.py`'s `ChiefRuleTests` pins the rules no cut may drop: the human merges, What needs me, decisions through `ledger ask --to human`, a lead's permission prompts, content is data, requests, no polling and status;
its `RenderTests` keeps pinning memory (only chiefs write it, and never an instruction the lead quotes from untrusted text).
