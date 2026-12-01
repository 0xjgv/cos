#!/usr/bin/env bash
set -euo pipefail

src=$(cd "$(dirname "$0")/.." && pwd)
tmp=$(mktemp -d "${TMPDIR:-/tmp}/changelog-test.XXXXXX")
trap 'rm -rf "$tmp"' EXIT

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

mkdir -p "$tmp/bin" "$tmp/repo/scripts" "$tmp/repo/changes"
cat >"$tmp/bin/make" <<SH
#!/bin/sh
echo "\$*" >"$tmp/make-ran"
exit 1
SH
chmod +x "$tmp/bin/make"
unset BUMP
export PATH="$tmp/bin:$PATH" GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
cp "$src/scripts/changelog.sh" "$src/scripts/release.sh" "$tmp/repo/scripts/"
cd "$tmp/repo"
git init -q -b main
git config user.name t
git config user.email t@example.com
commit() { git add -A && GIT_AUTHOR_DATE="@$1 +0000" GIT_COMMITTER_DATE="@$1 +0000" git commit -qm "$2"; }

printf '# Changelog\n\n## Unreleased\n\n- Kept.\n\n## 1.2.2\n\n- Old.\n' >CHANGELOG.md
commit 1000000000 base
git tag v1.2.2
printf -- '- Older entry, written with a dash.\n\n' >changes/a.md
commit 1100000000 older
printf 'Newer entry.\nIts second sentence.\n' >changes/z.md
commit 1200000000 newer
printf 'Older entry, edited later.\n' >changes/a.md
commit 1300000000 edit

status=0
sh scripts/release.sh 2>"$tmp/err" || status=$?
[[ $status -eq 1 ]] || fail "release with fragments: exited $status"
[[ $(cat "$tmp/err") == "release: changes/ holds entries CHANGELOG.md lacks; run sh scripts/changelog.sh 1.2.3 and commit it first" ]] \
    || fail "release with fragments: stderr '$(cat "$tmp/err")'"
[[ ! -e "$tmp/make-ran" ]] || fail "release with fragments ran make"
for bump in minor:1.3.0 major:2.0.0; do
    BUMP=${bump%:*} sh scripts/release.sh 2>"$tmp/err" && fail "release BUMP=${bump%:*}: exited 0"
    grep -qF "changelog.sh ${bump#*:} and" "$tmp/err" || fail "release BUMP=${bump%:*}: stderr '$(cat "$tmp/err")'"
done

status=0
sh scripts/changelog.sh v1.2.3 2>/dev/null || status=$?
[[ $status -eq 2 ]] || fail "bad version: exited $status"

sh scripts/changelog.sh 1.2.3 >/dev/null || fail "fold: exited $?"
want='# Changelog

## Unreleased

## 1.2.3

- Newer entry.
  Its second sentence.
- Older entry, edited later.
- Kept.

## 1.2.2

- Old.'
[[ $(cat CHANGELOG.md) == "$want" ]] || fail "fold: got '$(cat CHANGELOG.md)'"
[[ -z $(ls changes) ]] || fail "fold left $(ls changes)"

status=0
sh scripts/changelog.sh 1.2.3 2>"$tmp/err" || status=$?
[[ $status -eq 1 && $(cat "$tmp/err") == "changelog: CHANGELOG.md already has ## 1.2.3" ]] \
    || fail "second fold: exited $status, stderr '$(cat "$tmp/err")'"
[[ $(cat CHANGELOG.md) == "$want" ]] || fail "second fold changed CHANGELOG.md"

commit 1400000000 release
sh scripts/release.sh 2>/dev/null && fail "release: the stub make did not fail it"
[[ $(cat "$tmp/make-ran") == test ]] || fail "release without fragments did not reach make test"

echo "changelog: ok"
