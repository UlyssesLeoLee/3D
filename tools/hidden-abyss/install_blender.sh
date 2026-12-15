#!/usr/bin/env bash
set -euo pipefail
name=blender-4.5.3-linux-x64
base=https://download.blender.org/release/Blender4.5
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
curl --fail --location --retry 3 --silent --show-error "$base/$name.tar.xz" -o "$name.tar.xz"
curl --fail --location --retry 3 --silent --show-error "$base/blender-4.5.3.sha256" -o checksums
# Verify only this exact upstream archive.
awk -v n="$name.tar.xz" '$2==n || $2=="*"n {print $1 "  " n}' checksums > selected.sha256
test "$(wc -l < selected.sha256)" -eq 1
sha256sum -c selected.sha256
dest="$RUNNER_TEMP/blender-4.5.3"
mkdir -p "$dest"
tar -xJf "$name.tar.xz" -C "$dest" --strip-components=1
"$dest/blender" --version | head -n 1
echo "$dest" >> "$GITHUB_PATH"
