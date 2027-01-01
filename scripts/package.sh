#!/usr/bin/env bash
# ABOUTME: Packages idevice-configurator with its own Python as a deb, an rpm, an Arch package, a tar
# ABOUTME: archive and an AppImage for the host architecture, into dist/. Needs only buildah.

set -euo pipefail

NFPM_IMAGE="docker.io/goreleaser/nfpm:v2.48.0@sha256:d57a1452e7a019896b355f7b1ec67262278f6c503631f652d4fce7aef9ac8df7"
UV_IMAGE="ghcr.io/astral-sh/uv:0.14.0-trixie-slim@sha256:0b87012c8205662b20c0bd21ac93d06455e7b1d44a2c9a07ff41c02c397ce7c8"
APPIMAGE_IMAGE="localhost/idevice-configurator-appimage"

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
dist="${IDEVICE_CONFIGURATOR_DIST:-$root/dist}"
cache="${XDG_CACHE_HOME:-$HOME/.cache}/idevice-configurator-package"

# The PySide6 wheels need this glibc. The last part of their file names in uv.lock says so.
machine="$(uname -m)"
case "$machine" in
    x86_64) arch=amd64 glibc=2.34 ;;
    aarch64) arch=arm64 glibc=2.39 ;;
    *)
        echo "unsupported architecture: $machine" >&2
        exit 1
        ;;
esac
version="$(sed -n 's/^version = "\(.*\)"$/\1/p' "$root/pyproject.toml" | head -n 1)"
name="idevice-configurator-$version-linux-$machine"

staging="$(mktemp -d)"
trap 'rm -rf "$staging"' EXIT
mkdir -p "$staging/$name" "$cache" "$dist"

# A user cannot ask for more than the hard limit.
open_files="$(ulimit -Hn)"
if [ "$open_files" = unlimited ] || [ "$open_files" -gt 65536 ]; then
    open_files=65536
fi

# run_in IMAGE [buildah run options...] -- COMMAND...
# Runs COMMAND in a fresh working container of IMAGE, then removes it.
# buildah run ignores the image's entrypoint, so COMMAND names the program.
# nfpm keeps many files open, and some machines give a container a low limit.
run_in() {
    local image="$1" container status=0
    local options=()
    shift
    while [ "$1" != -- ]; do
        options+=("$1")
        shift
    done
    shift
    container="$(buildah from --quiet --ulimit "nofile=$open_files:$open_files" "$image")"
    buildah run "${options[@]}" "$container" -- "$@" || status=$?
    buildah rm "$container" >/dev/null
    return "$status"
}

run_in "$UV_IMAGE" \
    -v "$root:/src:ro,z" \
    -v "$staging/$name:/prefix:z" \
    -v "$cache:/root/.cache/uv:z" \
    -- /src/packaging/prefix/build-prefix.sh /src /prefix

tar -czf "$dist/$name.tar.gz" -C "$staging" --owner=0 --group=0 --numeric-owner "$name"

for packager in deb rpm archlinux; do
    run_in "$NFPM_IMAGE" \
        -v "$root/packaging:/packaging:ro,z" \
        -v "$staging/$name:/prefix:ro,z" \
        -v "$dist:/dist:z" \
        -e ARCH="$arch" \
        -e GLIBC="$glibc" \
        -e VERSION="$version" \
        -- nfpm package --config /packaging/nfpm.yaml --packager "$packager" --target /dist/
done

buildah build --layers --tag "$APPIMAGE_IMAGE" --file "$root/packaging/Containerfile.appimage" "$root/packaging"
run_in "$APPIMAGE_IMAGE" \
    -v "$staging/$name:/prefix:ro,z" \
    -v "$dist:/dist:z" \
    -- make-appimage /prefix "/dist/idevice-configurator-$version-$machine.AppImage"
