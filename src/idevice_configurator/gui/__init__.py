# ABOUTME: The desktop app. Its entry point works without PySide6, so it can say how to install it.
# ABOUTME: Everything that needs Qt is in the other modules of this package.
import sys

from idevice_configurator import former_name, windows_app
from idevice_configurator.errors import SupervisorError
from idevice_configurator.streams import open_closed_streams


def _report(text: str) -> None:
    if sys.platform == "win32" and sys.stderr is None:
        windows_app.message_box(text)
    else:
        print(text, file=sys.stderr)


def main() -> int:
    try:
        from idevice_configurator.gui.window import run
    except ImportError as error:
        _report(f"error: cannot load Qt: {error}\nInstall it with: uv sync --extra gui")
        return 1
    try:
        notices = former_name.move()
    except SupervisorError as error:
        _report(f"error: {error}")
        return 1
    open_closed_streams()
    return run(sys.argv, notices)
