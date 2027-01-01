#!/usr/bin/env bash
# ABOUTME: Makes an AppImage from the staged files: the runtime, then a squashfs of the application.
# ABOUTME: Runs in the image of packaging/Containerfile.appimage. Usage: make-appimage PREFIX OUTPUT

set -euo pipefail

prefix="$1"
output="$2"

work="$(mktemp -d)"
appdir="$work/AppDir"
mkdir "$appdir"
cp -a "$prefix" "$appdir/usr"
install -m 755 /AppRun "$appdir/AppRun"
cp "$prefix/share/applications/idevice-configurator.desktop" "$appdir/"
cp "$prefix/share/icons/hicolor/scalable/apps/idevice-configurator.svg" "$appdir/"
ln -s idevice-configurator.svg "$appdir/.DirIcon"

# The plugins of Qt look in this directory. $ORIGIN lets the libraries find each other there too.
qt="$appdir/usr/lib/idevice-configurator/lib/python3.14/site-packages/PySide6/Qt/lib"
for name in ICE SM xcb-cursor xcb-icccm xcb-image xcb-keysyms xcb-render-util xcb-util xcb-xkb xkbcommon-x11; do
    cp --dereference /usr/lib/*-linux-gnu/lib"$name".so.? "$qt/"
    # shellcheck disable=SC2016  # $ORIGIN is for the dynamic loader
    patchelf --set-rpath '$ORIGIN' "$qt"/lib"$name".so.?
done

mksquashfs "$appdir" "$work/squashfs" -comp zstd -root-owned -noappend -no-progress -quiet
cat /runtime "$work/squashfs" >"$output"
chmod 755 "$output"
