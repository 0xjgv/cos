#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
[ "$(git rev-parse --abbrev-ref HEAD)" = main ] || { echo "release: run on main" >&2; exit 1; }
[ -z "$(git status --porcelain)" ] || { echo "release: commit or stash changes first" >&2; exit 1; }
current=$(git describe --tags --abbrev=0 --match 'v[0-9]*') || { echo "release: no v* tag reachable from HEAD" >&2; exit 1; }
if [ "$(git rev-list -n1 "$current")" = "$(git rev-parse HEAD)" ]; then
    git push --atomic origin main "$current"
    exit 0
fi
version=$(echo "${current#v}" | awk -F. -v bump="${BUMP:-patch}" '{
    if (bump == "major") print $1 + 1 ".0.0"; else if (bump == "minor") print $1 "." $2 + 1 ".0"; else print $1 "." $2 "." $3 + 1 }')
! ls changes/*.md >/dev/null 2>&1 || { echo "release: changes/ holds entries CHANGELOG.md lacks; run sh scripts/changelog.sh $version and commit it first" >&2; exit 1; }
make test
git tag "v$version"
git push --atomic origin main "v$version"
echo "Pushed v$version; the Release workflow publishes it."
