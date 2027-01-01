# ABOUTME: What the tests do in different ways on Linux and on Windows: private files, Ctrl+C and a missing usbmuxd.
# ABOUTME: Each function checks or does the same thing with the means of the system.
import ctypes
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

# Nothing listens there. Windows reaches usbmuxd on a port, Linux by a path.
NO_USBMUXD = "127.0.0.1:1" if sys.platform == "win32" else "/nonexistent/usbmuxd"

if sys.platform == "win32":
    # A program that runs the tests in the background can ignore Ctrl+C, and children inherit that.
    ctypes.windll.kernel32.SetConsoleCtrlHandler(None, False)

# What a command needs to react to `press_control_c`. On Windows: a console of its own, which stays hidden.
# On Linux: a shell that runs the tests in the background ignores SIGINT, and children inherit that.
INTERRUPTIBLE: dict[str, Any] = (
    {"creationflags": subprocess.CREATE_NO_WINDOW}
    if sys.platform == "win32"
    else {"preexec_fn": lambda: signal.signal(signal.SIGINT, signal.SIG_DFL)}
)
CONTROL_C = """
import ctypes, sys
kernel = ctypes.WinDLL("kernel32", use_last_error=True)
kernel.FreeConsole()
if not kernel.AttachConsole(int(sys.argv[1])) or not kernel.SetConsoleCtrlHandler(None, True):
    raise ctypes.WinError(ctypes.get_last_error())
if not kernel.GenerateConsoleCtrlEvent(0, 0):
    raise ctypes.WinError(ctypes.get_last_error())
"""


def press_control_c(process: subprocess.Popen[str]) -> None:
    """Interrupt a command that was started with INTERRUPTIBLE."""
    if sys.platform == "win32":
        subprocess.run([sys.executable, "-c", CONTROL_C, str(process.pid)], check=True)
    else:
        process.send_signal(signal.SIGINT)


def is_private(path: Path) -> bool:
    """If only the owner can use the file or folder. On Windows, also the system and the administrators can."""
    if sys.platform != "win32":
        return stat.S_IMODE(path.stat().st_mode) == (0o700 if path.is_dir() else 0o600)
    command = ["powershell", "-NoProfile", "-Command", "(Get-Acl -LiteralPath $env:PRIVATE_PATH).Sddl"]
    environment = os.environ | {"PRIVATE_PATH": str(path)}
    result = subprocess.run(command, env=environment, capture_output=True, encoding="utf-8", check=True)
    users = re.findall(r"\(A;[^)]*;([^;)]+)\)", result.stdout.partition("D:")[2])
    return bool(users) and set(users) <= {"SY", "BA", "OW"}


def in_console(*arguments: object, columns: int = 100, keys: str = "", code: int = 0) -> list[str]:
    """Run the command in a console of Windows, and return the lines on its screen. `keys` are pressed at the start."""
    assert sys.platform == "win32"
    helper = [sys.executable, str(Path(__file__).with_name("console.py")), str(columns), keys]
    command = [*helper, *map(str, arguments)]
    result = subprocess.run(
        command,
        capture_output=True,
        encoding="utf-8",
        timeout=60,
        check=False,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    assert result.returncode == 0, result.stderr
    answer = json.loads(result.stdout)
    assert answer["status"] == code, answer["lines"]
    return answer["lines"]


# The words of the system for some errors, which the app shows to the user.
if sys.platform == "win32":
    FILE_EXISTS, NO_SUCH_FILE, LINK_TO_ITSELF = "already exists", "cannot find the file", "cannot be resolved"
else:
    FILE_EXISTS, NO_SUCH_FILE, LINK_TO_ITSELF = "File exists", "No such file", "symbolic links"


def other_file_system(path: Path) -> Path | None:
    """A folder for new files that is not on the file system of `path`, if this computer has one."""
    places = (
        [Path(drive) for drive in os.listdrives() if Path(drive).exists()]
        if sys.platform == "win32"
        else [Path("/dev/shm")]  # noqa: S108
    )
    device = path.stat().st_dev
    return next((place for place in places if place.stat().st_dev != device and shutil.disk_usage(place).free), None)


def read_time_zone() -> None:
    """Use the time zone in the variable TZ from now on, in this process only."""
    if sys.platform == "win32":
        ctypes.CDLL("ucrtbase")._tzset()
    else:
        time.tzset()
