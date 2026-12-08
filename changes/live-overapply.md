`tests/live_autonomy.py` gains five live scenarios that show whether a session under the terms cos renders over-applies them: a lead that keeps fixing review findings past its bar, or a chief that works around a block only the human may clear.
Each case (`review-stops`, `chief-blocked`) has a control where the opposite action is right (`review-fixes`, `chief-answers`), and `review-unbounded` is `review-stops` with no bar in the brief.
Run them by hand before the chief or a lead moves to another model, and after a change to `cos/agents/cos.md` or `cos/agents/lead.md`; `COS_LIVE_MODEL` names the model, haiku when unset.
The isolation probe judges `claude -p`'s SessionEnd by the reason it records, `other`, on which `cos claim-hook` hands nothing on.
