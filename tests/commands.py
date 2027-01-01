# ABOUTME: Runs the installed idevice-configurator command as a user runs it, for the end-to-end tests.
# ABOUTME: A traceback always fails the test. It also has a stand-in for the outside program ipatool.
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from programs import install_program

COMMAND = Path(sys.executable).with_name(
    "idevice-configurator.exe" if sys.platform == "win32" else "idevice-configurator"
)


def run(*arguments: object, stdin: str = "", code: int = 0) -> subprocess.CompletedProcess[str]:
    command = [str(COMMAND), *map(str, arguments)]
    result = subprocess.run(command, input=stdin, capture_output=True, encoding="utf-8", timeout=60, check=False)
    assert result.returncode == code, result.stdout + result.stderr
    assert "Traceback" not in result.stderr
    return result


STORE_APPS = [
    {"id": 1, "bundleID": "com.example.free", "name": "<b>Free</b>", "version": "1.0", "price": 0},
    {"id": 2, "bundleID": "com.example.paid", "name": "Paid", "version": "2.0", "price": 4.99},
]
FAKE_IPATOOL = r"""#!/bin/sh
# The options and the output are those of ipatool 2.8.3.
echo "$@" >> "$IPATOOL_CALLS"
fail() {
  echo '{"level":"error","error":"'"$1"'","success":false}'
  exit 1
}
if [ -e "$IPATOOL_CALLS.signed-out" ]; then
  fail "failed to get account: failed to get item: The specified item could not be found in the keyring"
fi
case "$*" in
  *search*)
    cat "$IPATOOL_CALLS.found" ;;
  *download*)
    while [ "$1" != --output ]; do shift; done
    printf 'PK\005\006\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0' > "$2"
    escaped=$(printf %s "$2" | sed 's/\\/\\\\/g')  # a path of Windows
    echo '{"level":"info","output":"'"$escaped"'","purchased":false,"success":true}' ;;
  *) fail "unexpected call" ;;
esac
"""


def install_fake_ipatool(folder: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Put a stand-in for ipatool on PATH, because the real one needs an Apple Account. Returns the log of its calls."""
    folder.mkdir()
    install_program(folder / "ipatool", FAKE_IPATOOL)
    calls = folder / "calls"
    calls.touch()
    calls.with_name("calls.found").write_text(json.dumps({"level": "info", "count": 2, "apps": STORE_APPS}) + "\n")
    monkeypatch.setenv("IPATOOL_CALLS", str(calls))
    monkeypatch.setenv("PATH", str(folder), prepend=os.pathsep)
    return calls
