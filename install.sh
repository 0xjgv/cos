#!/bin/sh
# Install or update cos from a checksummed release: `make install` installs the
# release just built in dist/; `cos update` runs the copy bundled in the installed
# wheel; it is also a release asset of https://github.com/0xjgv/cos/releases.
# COS_VERSION        release version, e.g. v0.1.0 (default: latest)
# COS_DOWNLOAD_BASE  release base URL, or a directory holding the assets (`make install`)
# A release URL is tried with anonymous curl, then with a logged-in `gh` (the repo is
# private), first as the repo owner's account when gh has it logged in, then as before.
# From a URL, a release whose version is already installed is not downloaded again; a
# local directory is always installed (a rebuilt wheel may keep its version).
# COS_HOME           where release wheels are kept (default: $HOME/.local/share/cos)
# COS_BIN_DIR        where uv puts the commands (default: `uv tool dir --bin`, usually $HOME/.local/bin)
# Installs `cos` and `ledger`, replacing whatever held those names in the bin dir;
# a reinstall over an older cos removes its old commands (cos-heartbeat, cos-close,
# cos-start, cos-evidence, retro, distill). ledger ships with cos: a standalone
# `ledger` uv tool is uninstalled. uv installs the wheel as a tool and downloads
# Python 3.11+ when none is present.
set -eu

REPO=0xjgv/cos
die() { echo "cos install: $*" >&2; exit 1; }

command -v uv >/dev/null 2>&1 || die "uv is required: https://docs.astral.sh/uv/"
if [ -n "${COS_BIN_DIR:-}" ]; then
    UV_TOOL_BIN_DIR=$COS_BIN_DIR
    export UV_TOOL_BIN_DIR
fi

sha256() {
    if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | awk '{print $1}'
    elif command -v shasum >/dev/null 2>&1; then shasum -a 256 "$1" | awk '{print $1}'
    else die "sha256sum or shasum is required"; fi
}

version=${COS_VERSION:-}
version=${version#v}
if [ -n "$version" ]; then
    printf '%s\n' "$version" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$' || die "COS_VERSION must look like v0.1.0"
fi
base=${COS_DOWNLOAD_BASE:-https://github.com/$REPO/releases}
base=${base%/}
case $base in
/*) release=$base ;;
*) if [ -n "$version" ]; then release=$base/download/v$version; else release=$base/latest/download; fi ;;
esac

gh_download() { gh release download ${version:+"v$version"} -R "$REPO" -p "$1" -O "$2" --clobber >/dev/null 2>&1; }

# fetch <file> <dest>: local directory, anonymous curl, then the GitHub CLI.
fetch() {
    case $release in
    /*) cp "$release/$1" "$2" 2>/dev/null && return 0 ;;
    *)
        curl -fsSL "$release/$1" -o "$2" 2>/dev/null && return 0
        if [ "$base" = "https://github.com/$REPO/releases" ] && command -v gh >/dev/null 2>&1; then
            # First as the repo owner's account when gh has it logged in (the active account
            # may not read the repo) and no GH_TOKEN or GITHUB_TOKEN is set; then as before.
            token=
            [ -n "${GH_TOKEN:-}${GITHUB_TOKEN:-}" ] || token=$(gh auth token --user "${REPO%%/*}" 2>/dev/null) || token=
            [ -n "$token" ] && (GH_TOKEN=$token; export GH_TOKEN; gh_download "$@") && return 0
            gh_download "$@" && return 0
        fi
        die "download failed: $release/$1 (the repo is private: log gh in to an account that can read $REPO)" ;;
    esac
    die "download failed: $release/$1"
}

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' 0
trap 'exit 1' HUP INT TERM

fetch checksums.txt "$tmp/checksums.txt"
wheel=$(awk -v v="$version" '{sub(/^\*/, "", $2)} $2 ~ /^cos-[0-9]+\.[0-9]+\.[0-9]+-py3-none-any\.whl$/ && (v == "" || $2 == "cos-" v "-py3-none-any.whl") {f = $2; n++} END {if (n == 1) print f}' "$tmp/checksums.txt")
[ -n "$wheel" ] || die "expected one cos wheel in $release/checksums.txt"
wheel_version=${wheel#cos-}
wheel_version=${wheel_version%-py3-none-any.whl}

bin_dir=$(uv tool dir --bin)
# at_version <cmd>: true when <cmd> in the bin dir reports the release's version.
at_version() { [ "$("$bin_dir/$1" version 2>/dev/null)" = "$wheel_version" ]; }
case $release in
/*) ;;
*) if at_version cos && at_version ledger && [ ! -d "$(uv tool dir)/ledger" ]; then
       echo "$bin_dir/cos is already up to date: $wheel_version"
       exit 0
   fi
   # Fetch the wheel from the release checksums.txt came from, even if a newer one appears meanwhile.
   version=$wheel_version
   release=$base/download/v$version ;;
esac

expected=$(awk -v name="$wheel" '{sub(/^\*/, "", $2)} $2 == name {print $1}' "$tmp/checksums.txt")
fetch "$wheel" "$tmp/$wheel"
[ "$(sha256 "$tmp/$wheel")" = "$expected" ] || die "checksum mismatch for $wheel"

# uv records the wheel's path, so keep it at a stable location.
home=${COS_HOME:-$HOME/.local/share/cos}
mkdir -p "$home/releases"
cp "$tmp/$wheel" "$home/releases/$wheel"

# --force replaces what held the names and reinstalls a rebuilt wheel of the same version.
install_wheel() {
    uv tool install --quiet --force --python '>=3.11' "$home/releases/$wheel" || die "uv tool install failed for $wheel"
}
install_wheel
# A standalone ledger tool's receipt still claims $bin_dir/ledger after --force takes it:
# uninstalling that tool later would delete cos's link. Remove it now (which also deletes
# the link), then install again to put the link back.
if [ -d "$(uv tool dir)/ledger" ]; then
    uv tool uninstall --quiet ledger || die "could not remove the old ledger tool"
    install_wheel
fi
for cmd in cos ledger; do
    installed=$("$bin_dir/$cmd" version) || die "installed $cmd does not run"
    [ "$installed" = "$wheel_version" ] || die "installed $cmd reported $installed"
done
echo "Installed $bin_dir/cos and $bin_dir/ledger: $wheel_version"
case :$PATH: in
*":$bin_dir:"*) ;;
*) echo "Add $bin_dir to PATH: export PATH=\"$bin_dir:\$PATH\"" ;;
esac
