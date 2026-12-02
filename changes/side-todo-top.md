`cos side` shows the to-do at the top, always open but on a short pane, a third of the rows at most so the selected item still shows; `t` is gone.
Its last row names, in words, only the keys the selected item takes, and `?` shows every key with its meaning.
An ask's options and its next row are never cut: on a pane too short for them it says `options hidden: enlarge the pane` above the keys, leaves Enter and `1`-`9` out of them and refuses them and `a` until the options fit; below 60 columns a long option wraps instead of ending in `…`.
`make test` empties `COS_INVOKED_AS`, so it passes under `cos check`, which set it and failed `tests/cos-start.sh`'s rerun line.
