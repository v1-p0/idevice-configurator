# ABOUTME: What the desktop app needs on Windows, where it has no console: a name for the taskbar and visible errors.
# ABOUTME: On the other systems, these functions change nothing.
import ctypes
import subprocess
import sys

TASKBAR_NAME = "v1p0.idevice-configurator"
ERROR_ICON = 0x10


def message_box(text: str) -> None:
    if sys.platform == "win32":
        ctypes.windll.user32.MessageBoxW(None, text, "iDevice Configurator", ERROR_ICON)


def set_taskbar_name() -> None:
    """Windows groups the windows of a program by this name. Without it, all Python programs share one button."""
    if sys.platform == "win32":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(TASKBAR_NAME)


def hidden_program() -> int:
    """The creation flags for a console program. Without a console to share, Windows would open a window for it."""
    if sys.platform == "win32" and not ctypes.windll.kernel32.GetConsoleWindow():
        return subprocess.CREATE_NO_WINDOW
    return 0
