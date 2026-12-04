A behaviour rule a lead invents no longer reaches the human's merge looking like the spec.
The lead's brief check writes `.cos/brief-check/<head>.md`: each rule the diff adds or changes with the brief or ticket line that asks for it, or `UNASKED`, then every writer of a changed field or state transition, and the inputs to each path that deletes or overwrites data.
`cos evidence` fails while that file is missing at the PR head,
names another head,
lacks a section header,
is not UTF-8,
holds a second Rules heading,
opens with another or follows Rules with one other than Writers,
holds no Rules line,
a malformed one (an `asked by` must quote a line) or one id on two,
and while an UNASKED rule's id is missing from the evidence's new `rules` list (`{id, rule, decision}`, each id once, the decision `asked <item>`, `assumption` or `removed`),
or marked `removed` while the head's brief check still names it;
on a pass it prints `rules: <n> asked, <m> unasked` and each unasked rule.
`cos evidence --strict`, as `cos merge-verified` runs it, holds a gated lead to the same file, so a standing approval lapses at a head without one.
The chief's merge question for a ready PR adds `Adds N rules the ticket did not ask for: ...`, from the UNASKED rules of the brief check at its head, each cut to 80 characters with `…`;
when the lead's terms ask for brief checks (the same gate as `cos evidence`) but none names that head, it says that no brief check names this head's rules.
The lead terms change on every ledger: the brief check's prompt asks for the file, its Rules from the PR's whole diff at every head and each `asked by` quoting the brief, the ticket or a decision of the chief or the human, never the lead's own words;
the evidence carries `rules`, the PR body lists them and follows each change, and the question to `reviewer` carries the brief's text and asks for unasked rules, writers and deleting paths.
The packaged `reviewer` role ends an answer to a question that carries a brief or ticket with those three lists; a reviewer teammate made before this release keeps its own `PROFILE.md`, so add the line from `cos/agents/teammates/reviewer.md` to it or make it anew.
A lead started before this release keeps a terms file without the rules list, so `cos evidence` prints `unverified: rules: <task>'s terms predate the rules list` for it, whatever its evidence's `rules` hold, and does not fail until `cos start --recover` writes its terms anew;
a restart, or a `cos revive` that resumes the lead's conversation, keeps the old file.
