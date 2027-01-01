#!/usr/bin/env bash
# ABOUTME: Fills an empty directory with the files that a package installs under /usr: Python, all
# ABOUTME: the dependencies, the two commands and the desktop entry. Usage: build-prefix.sh SOURCE PREFIX

# Runs in the uv image that scripts/package.sh names. The distributions have no
# Python 3.14 and no current pymobiledevice3, so the package brings both. The
# result is relocatable: an AppImage and a tar archive run it from any directory.

set -euo pipefail

source="$1"
prefix="$2"
app="$prefix/lib/idevice-configurator"

export UV_PYTHON_INSTALL_DIR=/tmp/python UV_LINK_MODE=copy UV_NO_PROGRESS=1

mkdir -p "$app" "$prefix/bin"

uv python install --no-bin 3.14
python="$(realpath "$(uv python find --managed-python 3.14)")"
cp -a "$(dirname "$(dirname "$python")")/." "$app"

# The locked versions and checksums of uv.lock, and only wheels, so no package runs code here.
uv export --project "$source" --locked --no-dev --extra gui --no-emit-project --no-header --quiet \
    --output-file /tmp/requirements.txt
uv build --wheel --out-dir /tmp/wheel "$source"
install_into_app() {
    uv pip install --python "$app/bin/python3" --break-system-packages --no-deps "$@"
}
install_into_app --require-hashes --only-binary :all: --requirements /tmp/requirements.txt
install_into_app /tmp/wheel/*.whl

# The commands that pip writes have the path of this build in their first line.
find "$app/bin" -mindepth 1 \( -not -name 'python*' -or -name '*-config' \) -delete

write_command() {
    local name="$1" module="$2"
    # sh starts the Python beside the file, and Python sees the same line as a string.
    cat >"$app/bin/$name" <<COMMAND
#!/bin/sh
'''exec' "\$(dirname -- "\$(realpath -- "\$0")")/python3" -I "\$0" "\$@"
' '''
import sys

from $module import main

sys.exit(main())
COMMAND
    chmod 755 "$app/bin/$name"
    ln -s "../lib/idevice-configurator/bin/$name" "$prefix/bin/$name"
}
write_command idevice-configurator idevice_configurator.cli
write_command idevice-configurator-gui idevice_configurator.gui

# Parts that the app never loads: the C headers, Tk, the tests of Python and the developer tools of Qt.
library="$app/lib/python3.14"
qt="$library/site-packages/PySide6"
rm -rf "${app:?}"/{include,share} "${app:?}"/lib/{pkgconfig,tcl*,tk*,itcl*,thread*,libtcl*,libtk*}
rm -rf "${library:?}"/{test,idlelib,tkinter,turtledemo,ensurepip,config-3.14-*}
rm -rf "${qt:?}"/{assistant,designer,linguist,lrelease,lupdate,qmlformat,qmllint,qmlls,balsam,balsamui,svgtoqml}
rm -rf "${qt:?}"/{Qt/libexec,Qt/plugins/designer,Qt/plugins/sqldrivers,include,scripts,typesystems}

# Nobody can write below /usr, so compile now. The check of the time would fail in a package.
find "$app" -name '*.pyc' -delete
"$app/bin/python3" -I -m compileall -q -j 0 --invalidation-mode unchecked-hash "$library"

install -D -m 644 "$source/packaging/prefix/idevice-configurator.desktop" -t "$prefix/share/applications"
install -D -m 644 "$source/src/idevice_configurator/gui/app-icon.svg" \
    "$prefix/share/icons/hicolor/scalable/apps/idevice-configurator.svg"
install -D -m 644 "$source/LICENSE" -t "$prefix/share/licenses/idevice-configurator"
install -D -m 644 "$source"/{README,CONTRIBUTING,SECURITY}.md -t "$prefix/share/doc/idevice-configurator"
cp -R "$source/docs" "$prefix/share/doc/idevice-configurator/"
