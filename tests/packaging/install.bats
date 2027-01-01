#!/usr/bin/env bats
# ABOUTME: End-to-end test of the built packages: each is installed in a clean container of its target
# ABOUTME: distribution. There the command-line tool must work and the desktop app must open its window.

DEBIAN_IMAGE="docker.io/library/debian:13@sha256:db311a288aef4e4e0a3c2c1de9a948150774c7a16ac449fc117c899faff8902c"
UBUNTU_IMAGE="docker.io/library/ubuntu:24.04@sha256:fe81560990fae86dc4743202b2cb4d3df98d0bcf949173cecef15ce1127ef852"
FEDORA_IMAGE="docker.io/library/fedora:44@sha256:15da97ed9aa94dd3d92c3925eb89520f6c80e07ea7ee24cba848d1f8b6912b3e"
ARCH_IMAGE="docker.io/library/archlinux:latest@sha256:7ce4d7b3fadf988721f261c0905557907eaa30f6edc3ada279b0515cdfe567bc"

# Commands that every package must pass, as an ordinary user.
# The app has no end of its own, so 124 from timeout means that its window stayed open.
# ldd proves that the package names all the system libraries of the plugins of Qt. One plugin also needs a
# libQt6 library of PySide6-Addons, which the app does not use.
# shellcheck disable=SC2016  # the container expands these
CHECKS='
check() {
    local cli="$1" gui="$2" status=0
    "$cli" --help | grep "usage: idevice-configurator" >/dev/null
    "$cli" profile kinds | grep -i "wi-fi" >/dev/null
    QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software timeout 15 "$gui" >/tmp/gui.log 2>&1 || status=$?
    [ "$status" -eq 124 ] || { cat /tmp/gui.log; echo "the app ended with $status"; return 1; }
    ! grep -i -E "error|cannot|no such" /tmp/gui.log
}
check_libraries() {
    local plugins="$1/lib/python3.14/site-packages/PySide6/Qt/plugins"
    ! ldd "$plugins"/platforms/libq{xcb,wayland}.so "$plugins"/{iconengines,imageformats,tls}/*.so |
        grep "not found" | grep -v libQt6
}
'

setup_file() {
    local root
    root="$(cd "$BATS_TEST_DIRNAME/../.." && pwd)"
    export DIST="${IDEVICE_CONFIGURATOR_DIST:-$root/dist}"
    VERSION="$(sed -n 's/^version = "\(.*\)"$/\1/p' "$root/pyproject.toml" | head -n 1)"
    export VERSION
    export AUR="$root/packaging/aur/idevice-configurator-bin"
}

# The one package in $DIST matching the glob, or a failure naming the glob.
package() {
    # The pattern is left unquoted on purpose: it is a glob.
    # shellcheck disable=SC2206
    local matches=("$DIST"/$1)
    if [ "${#matches[@]}" -ne 1 ] || [ ! -f "${matches[0]}" ]; then
        echo "expected exactly one package matching $DIST/$1" >&2
        return 1
    fi
    basename "${matches[0]}"
}

# Run a command in a fresh working container of the image, then remove the container.
# $DIST is at /dist and the AUR recipe at /aur.
run_in() {
    local image="$1" command="$2" container status=0
    # --quiet keeps the image pull progress out of the captured output.
    container="$(buildah from --quiet "$image")"
    buildah run -v "$DIST:/dist:ro,z" -v "$AUR:/aur:ro,z" "$container" -- \
        bash -euo pipefail -c "$CHECKS $command" || status=$?
    buildah rm "$container" >/dev/null
    return "$status"
}

# Install with the command, then check the installed package.
install_and_check() {
    run_in "$1" "
        ( set -e; $2 ) >/tmp/install.log 2>&1 || { tail -n 40 /tmp/install.log; exit 1; }
        useradd --create-home tester
        test -s /usr/share/applications/idevice-configurator.desktop
        check_libraries /usr/lib/idevice-configurator
        export -f check
        runuser -u tester -- bash -euo pipefail -c 'cd; check idevice-configurator idevice-configurator-gui'"
}

deb_arch() {
    case "$(uname -m)" in
        x86_64) echo amd64 ;;
        aarch64) echo arm64 ;;
    esac
}

@test "the deb works on Debian 13" {
    deb="$(package "idevice-configurator_${VERSION}-*_$(deb_arch).deb")"
    install_and_check "$DEBIAN_IMAGE" "apt-get update; apt-get install -y --no-install-recommends /dist/$deb"
}

@test "the deb works on Ubuntu 24.04" {
    deb="$(package "idevice-configurator_${VERSION}-*_$(deb_arch).deb")"
    install_and_check "$UBUNTU_IMAGE" "apt-get update; apt-get install -y --no-install-recommends /dist/$deb"
}

@test "the rpm works on Fedora 44" {
    rpm="$(package "idevice-configurator-${VERSION}-*.$(uname -m).rpm")"
    install_and_check "$FEDORA_IMAGE" "dnf install -y /dist/$rpm util-linux"
}

@test "the Arch package works on Arch Linux" {
    # Arch Linux publishes no official image for aarch64.
    if [ "$(uname -m)" != x86_64 ]; then
        skip "no official Arch Linux image for $(uname -m)"
    fi
    pkg="$(package "idevice-configurator-${VERSION}-*-x86_64.pkg.tar.zst")"
    install_and_check "$ARCH_IMAGE" "pacman -Syu --noconfirm; pacman -U --noconfirm /dist/$pkg"
}

@test "the AUR package builds and works on Arch Linux" {
    if [ "$(uname -m)" != x86_64 ]; then
        skip "no official Arch Linux image for $(uname -m)"
    fi
    archive="$(package "idevice-configurator-${VERSION}-linux-x86_64.tar.gz")"
    # makepkg uses the archive beside the PKGBUILD and downloads nothing.
    # PKGEXT makes it skip the compression, which takes minutes here.
    install_and_check "$ARCH_IMAGE" "
        pacman -Syu --noconfirm --needed base-devel
        useradd --create-home builder
        echo 'builder ALL=(ALL) NOPASSWD: ALL' >/etc/sudoers.d/builder
        install -d -o builder /build
        install -o builder -m 644 /aur/PKGBUILD /dist/$archive /build
        cd /build
        runuser -u builder -- env PKGEXT=.pkg.tar makepkg --syncdeps --install --noconfirm
        test -s /usr/share/licenses/idevice-configurator-bin/LICENSE"
}

@test "the tar archive works from any directory on Debian 13" {
    archive="$(package "idevice-configurator-${VERSION}-linux-$(uname -m).tar.gz")"
    run_in "$DEBIAN_IMAGE" "
        { apt-get update && apt-get install -y --no-install-recommends \
            libdbus-1-3 libegl1 libfontconfig1 libgl1 libglib2.0-0t64 libgssapi-krb5-2 libxkbcommon0 libzstd1; } >/dev/null 2>&1
        mkdir '/opt/a directory'
        tar -xzf /dist/$archive -C '/opt/a directory'
        cd '/opt/a directory/idevice-configurator-$VERSION-linux-$(uname -m)/bin'
        check ./idevice-configurator ./idevice-configurator-gui"
}

@test "the AppImage has the X11 libraries that Debian 13 does not install" {
    # A container has no FUSE, so the AppImage extracts itself.
    image="$(package "idevice-configurator-${VERSION}-$(uname -m).AppImage")"
    run_in "$DEBIAN_IMAGE" "
        { apt-get update && apt-get install -y --no-install-recommends libdbus-1-3 libegl1 libfontconfig1 libgl1 \
            libglib2.0-0t64 libgssapi-krb5-2 libwayland-cursor0 libwayland-egl1 libxcb-shape0 libxcb-randr0 \
            libxcb-shm0 libxcb-sync1 libzstd1 libxcb-xfixes0 libxcb-render0 libx11-xcb1 libxkbcommon0; } >/dev/null 2>&1
        ! ldconfig -p | grep xcb-cursor || exit 1
        export APPIMAGE_EXTRACT_AND_RUN=1
        check /dist/$image /dist/$image
        cd /tmp && /dist/$image --appimage-extract >/dev/null
        check_libraries squashfs-root/usr/lib/idevice-configurator"
}

@test "the .SRCINFO of the AUR package is up to date" {
    # The release job pushes both files and does not run makepkg.
    if [ "$(uname -m)" != x86_64 ]; then
        skip "no official Arch Linux image for $(uname -m)"
    fi
    run_in "$ARCH_IMAGE" "
        cp /aur/PKGBUILD /tmp
        cd /tmp
        runuser -u nobody -- makepkg --printsrcinfo >/tmp/expected
        [ \"\$(cat /aur/.SRCINFO)\" = \"\$(cat /tmp/expected)\" ]"
}
