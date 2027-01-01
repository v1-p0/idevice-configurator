# ABOUTME: Tests how the desktop app starts on Windows: no console, its own button in the taskbar, and visible errors.
# ABOUTME: Also tests what the user reads if the service of Apple does not run.
import ctypes
import subprocess
import sys
from importlib.metadata import entry_points
from pathlib import Path
from types import SimpleNamespace

import pytest
from pymobiledevice3.exceptions import ConnectionFailedToUsbmuxdError

from idevice_configurator import gui, windows_app
from idevice_configurator.errors import describe

WINDOW = "idevice_configurator.gui.window"


def refuse(*_: object) -> None:
    raise PermissionError(13, "Permission denied")


def test_the_error_without_the_service_of_apple_says_to_open_its_app(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    text = describe(ConnectionFailedToUsbmuxdError())
    assert "Install the app Apple Devices" in text
    assert "open it and accept its license" in text


def test_only_the_desktop_app_starts_without_a_console() -> None:
    def names(group: str) -> set[str]:
        return {entry.name for entry in entry_points(group=group) if entry.value.startswith("idevice_configurator")}

    assert names("console_scripts") == {"idevice-configurator"}
    assert names("gui_scripts") == {"idevice-configurator-gui"}


def test_without_qt_and_without_a_console_a_dialog_shows_the_error(monkeypatch: pytest.MonkeyPatch) -> None:
    shown: list[str] = []
    monkeypatch.setitem(sys.modules, WINDOW, None)
    monkeypatch.setattr(windows_app, "message_box", shown.append)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    assert gui.main() == 1
    assert len(shown) == 1
    assert "uv sync --extra gui" in shown[0]


def test_without_qt_a_terminal_shows_the_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setitem(sys.modules, WINDOW, None)
    assert gui.main() == 1
    assert "uv sync --extra gui" in capsys.readouterr().err


def test_the_desktop_app_can_write_without_a_console(monkeypatch: pytest.MonkeyPatch) -> None:
    def run(arguments: list[str], notices: list[str]) -> int:
        del arguments, notices
        for stream in (sys.stdout, sys.stderr):
            stream.write("text")
            stream.close()
        return 0

    monkeypatch.setitem(sys.modules, WINDOW, SimpleNamespace(run=run))
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    assert gui.main() == 0


def test_the_desktop_app_moves_the_former_data_before_its_window_reads_it(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (home / "config/iphone-supervisor").mkdir(parents=True)

    def run(arguments: list[str], notices: list[str]) -> int:
        del arguments
        assert (home / "config/idevice-configurator").is_dir()
        assert notices == []
        return 0

    monkeypatch.setitem(sys.modules, WINDOW, SimpleNamespace(run=run))
    assert gui.main() == 0


def test_the_desktop_app_does_not_start_without_the_former_data(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (home / "data/iphone-supervisor").mkdir(parents=True)
    monkeypatch.setattr(Path, "rename", refuse)
    monkeypatch.setitem(sys.modules, WINDOW, SimpleNamespace(run=refuse))
    assert gui.main() == 1
    assert "Cannot move" in capsys.readouterr().err


def test_windows_knows_the_app_by_its_own_name() -> None:
    """Without this name, all Python programs share one button in the taskbar."""
    windows_app.set_taskbar_name()
    if sys.platform == "win32":
        name = ctypes.c_wchar_p()
        assert ctypes.windll.shell32.GetCurrentProcessExplicitAppUserModelID(ctypes.byref(name)) == 0
        assert name.value == windows_app.TASKBAR_NAME


def test_a_program_stays_hidden_only_if_there_is_no_console_to_share() -> None:
    if sys.platform != "win32":
        assert windows_app.hidden_program() == 0
        return
    hidden = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=subprocess.SW_HIDE)
    code = "from idevice_configurator import windows_app; print(windows_app.hidden_program())"
    # pythonw.exe runs the desktop app, and it never has a console.
    for program, expected in (("python.exe", 0), ("pythonw.exe", subprocess.CREATE_NO_WINDOW)):
        result = subprocess.run(
            [Path(sys.executable).with_name(program), "-c", code],
            capture_output=True,
            check=True,
            creationflags=subprocess.CREATE_NEW_CONSOLE,
            startupinfo=hidden,
        )
        assert int(result.stdout) == expected
