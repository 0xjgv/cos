#!/bin/sh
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
if [ -n "$version" ] && [ "$version" != main ]; then
    printf '%s\n' "$version" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$' || die "COS_VERSION must look like v0.1.0"
fi
base=${COS_DOWNLOAD_BASE:-https://github.com/$REPO/releases}
base=${base%/}
case $base in
/*) release=$base ;;
*) if [ -n "$version" ]; then release=$base/download/v$version; else release=$base/latest/download; fi ;;
esac

gh_download() { gh release download ${version:+"v$version"} -R "$REPO" -p "$1" -O "$2" --clobber >/dev/null 2>&1; }

fetch() {
    case $release in
    /*) cp "$release/$1" "$2" 2>/dev/null && return 0 ;;
    *)
        curl -fsSL "$release/$1" -o "$2" 2>/dev/null && return 0
        if [ "$base" = "https://github.com/$REPO/releases" ] && command -v gh >/dev/null 2>&1; then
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

bin_dir=$(uv tool dir --bin)
# Each Claude Code config cos launches from, once: this shell's, ~/.claude, the leads' and each account
# (~/.claude-<name> holding .claude.json, as cos/bin/actions.py accounts() lists them).
claude_configs() {
    for config in "${CLAUDE_CONFIG_DIR:-$HOME/.claude}" "$HOME/.claude" ${COS_LEAD_CONFIG:+"$COS_LEAD_CONFIG"}; do
        printf '%s\n' "${config%/}"
    done
    for config in "$HOME"/.claude-*; do
        case ${config#"$HOME/.claude-"} in ''|[!A-Za-z0-9]*|*[!A-Za-z0-9_-]*) continue ;; esac
        if [ -f "$config/.claude.json" ]; then printf '%s\n' "$config"; fi
    done
}
# Link each skill the installed package ships (cos/skills/<name>/SKILL.md) into each of those configs
# and into ~/.agents, the user-global Agent Skills dir codex and agy read.
# A link into a cos install (this one or an older one) or a dangling one is renewed; the user's own
# directory or link is left alone. A failure warns: the install and its service refresh go on.
link_skill() {
    skills=$("$(uv tool dir)/cos/bin/python" -I -c 'import cos, os; print(os.path.join(os.path.dirname(cos.__file__), "skills"))') ||
        { echo "cos install: cannot find the installed cos package: its skills are not linked" >&2; return 0; }
    { claude_configs; printf '%s\n' "$HOME/.agents"; } | awk '!seen[$0]++' | while IFS= read -r config; do
        for skill in "$skills"/*/; do
            [ -f "${skill}SKILL.md" ] || continue
            skill=${skill%/}
            name=${skill##*/}
            link=$config/skills/$name
            if [ -L "$link" ] && [ -e "$link" ]; then
                case $(readlink "$link") in */site-packages/cos/skills/"$name") ;; *) continue ;; esac
            elif [ -e "$link" ]; then
                continue
            fi
            { mkdir -p "${link%/*}" && ln -sfn "$skill" "$link"; } ||
                echo "cos install: could not link the $name skill at $link" >&2
        done
    done
}
# Reload this cos's launchd jobs on the new code, exit 3 when that fails, then list what older versions left (a rollback's
# cos may lack that).
refresh() {
    "$bin_dir/cos" install-launchd --refresh ||
        { echo "cos install: installed, but the service refresh failed: run \`cos install-launchd\`" >&2; exit 3; }
    if "$bin_dir/cos" help leftovers >/dev/null 2>&1; then
        "$bin_dir/cos" leftovers || echo "cos install: the list of leftovers above is not whole" >&2
    fi
}
# `cos version` prints `<version> (<commit>)`, `ledger version` the version alone.
at_version() { v=$("$bin_dir/$1" version 2>/dev/null) && [ "${v%% *}" = "$wheel_version" ]; }
# Run one step of `cos update main`: a failure names the step with what it printed on stderr as the cause.
step() {
    name=$1 code=0
    shift
    { err=$("$@" 2>&1 >&3) || code=$?; } 3>&1
    if [ "$code" -eq 3 ]; then name=refresh; fi
    if [ "$code" -ne 0 ]; then echo "cos update: $name: ${err:-exit $code}" >&2; exit 1; fi
    if [ -n "$err" ]; then printf '%s\n' "$err" >&2; fi
}
# COS_VERSION=main, as `cos update main` sets it: what `make install` does, in a clone of main.
if [ "$version" = main ]; then
    src=$tmp/cos
    step clone env GIT_TERMINAL_PROMPT=0 git clone -q --branch main "${COS_SOURCE:-https://github.com/$REPO}" "$src"
    # The line `cos version` prints for a build of it, stamped as scripts/package.sh does.
    tag=$(git -C "$src" describe --tags --abbrev=0 --match 'v[0-9]*' 2>/dev/null) || tag=
    build="${tag#v} ($(git -C "$src" describe --always --exclude '*'))"
    wheel_version=${tag#v}
    echo "Cloned main: $build"
    if [ "$("$bin_dir/cos" version 2>/dev/null)" = "$build" ] && at_version ledger && [ ! -d "$(uv tool dir)/ledger" ]; then
        link_skill
        echo "$bin_dir/cos is already at main's head: nothing to build or install"
        step refresh refresh
    else
        step build sh "$src/scripts/package.sh" dist
        step install python3 "$src/scripts/restate_cutover.py"
        step install env -u COS_VERSION COS_DOWNLOAD_BASE="$src/dist" sh "$src/dist/install.sh"
    fi
    echo "cos version: $("$bin_dir/cos" version)"
    exit 0
fi

fetch checksums.txt "$tmp/checksums.txt"
wheel=$(awk -v v="$version" '{sub(/^\*/, "", $2)} $2 ~ /^cos-[0-9]+\.[0-9]+\.[0-9]+-py3-none-any\.whl$/ && (v == "" || $2 == "cos-" v "-py3-none-any.whl") {f = $2; n++} END {if (n == 1) print f}' "$tmp/checksums.txt")
[ -n "$wheel" ] || die "expected one cos wheel in $release/checksums.txt"
wheel_version=${wheel#cos-}
wheel_version=${wheel_version%-py3-none-any.whl}

case $release in
/*) ;;
*) if at_version cos && at_version ledger && [ ! -d "$(uv tool dir)/ledger" ]; then
       link_skill
       echo "$bin_dir/cos is already up to date: $wheel_version"
       refresh  # an install cut short, or one whose refresh failed, stops here the next time
       exit 0
   fi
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
    [ "${installed%% *}" = "$wheel_version" ] || die "installed $cmd reported $installed"
done
link_skill
echo "Installed $bin_dir/cos and $bin_dir/ledger: $wheel_version"
refresh
case :$PATH: in
*":$bin_dir:"*) ;;
*) echo "Add $bin_dir to PATH: export PATH=\"$bin_dir:\$PATH\"" ;;
esac
