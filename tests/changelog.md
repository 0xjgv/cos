`tests/changelog.sh`: `scripts/changelog.sh` and the guard in `scripts/release.sh` on a temp repo with a stub `make`: the release refused while `changes/` holds a fragment,
naming the fold command with the next version (1.2.3 with `BUMP` unset, whatever the caller's shell holds; 1.3.0 for `BUMP=minor`, 2.0.0 for `BUMP=major`),
before it runs `make test`;
a version that is not `X.Y.Z` refused with exit 2;
the fold turning `## Unreleased` into `## 1.2.3` under a new empty `## Unreleased`,
with the fragments as bullets above the one already there,
newest first by the commit that added each (a later edit does not move one, a leading `- ` is dropped, a second line is indented into its bullet),
and the fragments deleted;
a second fold to the same version refused with `CHANGELOG.md` unchanged;
and the release going on to `make test` once no fragment is left.
