#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
version=${1-}
printf '%s\n' "$version" | grep -Eqx '[0-9]+\.[0-9]+\.[0-9]+' || { echo "usage: sh scripts/changelog.sh X.Y.Z" >&2; exit 2; }
grep -qx '## Unreleased' CHANGELOG.md || { echo "changelog: CHANGELOG.md has no ## Unreleased" >&2; exit 1; }
! grep -qx "## $version" CHANGELOG.md || { echo "changelog: CHANGELOG.md already has ## $version" >&2; exit 1; }
tmp=$(mktemp -d)
trap 'rm -rf "$tmp" CHANGELOG.md.new' 0
trap 'exit 1' HUP INT TERM
now=$(date +%s)
for f in changes/*.md; do
    [ -e "$f" ] || continue
    added=$(git log --diff-filter=A --format=%ct -- "$f" | tail -n 1)
    printf '%s %s\n' "${added:-$now}" "$f"
done | sort -k1,1nr -k2 >"$tmp/order"
while read -r _ f; do
    awk '!started && !/./ { next }
        !started { started = 1; sub(/^- /, ""); print "- " $0; next }
        /./ { printf "%s", gap; gap = ""; print "  " $0; next }
        { gap = gap "\n" }' "$f"
done <"$tmp/order" >"$tmp/bullets"
awk -v version="$version" -v bullets="$tmp/bullets" '
    function release(    line, body) {
        while ((getline line < bullets) > 0) body = body "\n" line
        body = body kept
        sub(/\n+$/, "", body)
        print ""; print "## " version
        if (body != "") print body
        print ""
    }
    state == 1 && /^## / { release(); state = 2 }
    state == 1 { if (kept != "" || $0 != "") kept = kept "\n" $0; next }
    { print }
    $0 == "## Unreleased" && state == 0 { state = 1 }
    END { if (state == 1) release() }' CHANGELOG.md >CHANGELOG.md.new
mv CHANGELOG.md.new CHANGELOG.md
while read -r _ f; do rm "$f"; done <"$tmp/order"
echo "changelog: folded changes/ into ## $version; commit CHANGELOG.md and the deleted fragments"
