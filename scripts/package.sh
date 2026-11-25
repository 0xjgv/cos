#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
tag=$(git describe --tags --abbrev=0 --match 'v[0-9]*' 2>/dev/null) || { echo "package: no v* tag reachable from HEAD (fetch tags)" >&2; exit 1; }
version=${tag#v}
printf '%s\n' "$version" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$' || { echo "package: tag $tag is not vX.Y.Z" >&2; exit 1; }
out=${1:-dist}
wheel=cos-$version-py3-none-any.whl
src=$(mktemp -d)
trap 'rm -rf "$src"' 0
trap 'exit 1' HUP INT TERM
cp -R pyproject.toml install.sh cos "$src/"
commit=$(git describe --always --dirty --exclude '*')
sed -i.bak -e "s/^__version__ = \".*\"$/__version__ = \"$version\"/" -e "s/^__commit__ = \".*\"$/__commit__ = \"$commit\"/" "$src/cos/__init__.py" && rm "$src/cos/__init__.py.bak"
rm -rf "$out" && mkdir -p "$out"
uv build --quiet --wheel --out-dir "$out" "$src"
rm -f "$out/.gitignore"
[ -f "$out/$wheel" ] || { echo "package: uv build did not write $out/$wheel" >&2; exit 1; }
cp install.sh "$out/install.sh"
cd "$out"
if command -v sha256sum >/dev/null 2>&1; then sum="sha256sum"; else sum="shasum -a 256"; fi
$sum "$wheel" install.sh > checksums.txt
echo "$out/$wheel"
