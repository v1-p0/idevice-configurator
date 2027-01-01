# ABOUTME: Tests which Qt plugin tells the app about the desktop, for example about its dark mode.
# ABOUTME: A desktop can ask for a plugin that only the Qt of the system has, not the Qt of this app.
import os
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest
from session_bus import session_bus

from idevice_configurator.gui.window import use_desktop_theme

VARIABLE = "QT_QPA_PLATFORMTHEME"
ON_LINUX = sys.platform == "linux"  # elsewhere, Qt asks the system without a plugin, and nothing changes


@pytest.fixture
def folder() -> Iterator[Path]:
    """Not in tmp_path, because the path of a socket has a limit of about 108 characters."""
    with tempfile.TemporaryDirectory(prefix="bus-") as directory:
        yield Path(directory)


@pytest.fixture
def portal(folder: Path) -> Iterator[str]:
    """The address of a bus with a portal. Elsewhere than on Linux, the app must not look at it."""
    if ON_LINUX:
        with session_bus(folder, portal=True) as address:
            yield address
    else:
        yield "unix:path=/run/user/1/bus"


@pytest.mark.parametrize("wanted", [None, "", "qtengine", "qt6ct"])
def test_the_app_asks_the_desktop_if_the_plugin_is_missing(
    monkeypatch: pytest.MonkeyPatch, portal: str, wanted: str | None
) -> None:
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", portal)
    monkeypatch.setenv(VARIABLE, wanted or "")
    if wanted is None:
        monkeypatch.delenv(VARIABLE)
    use_desktop_theme()
    assert os.environ.get(VARIABLE) == ("xdgdesktopportal" if ON_LINUX else wanted)


def test_a_plugin_that_exists_stays(monkeypatch: pytest.MonkeyPatch, portal: str) -> None:
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", portal)
    monkeypatch.setenv(VARIABLE, "gtk3")
    use_desktop_theme()
    assert os.environ[VARIABLE] == "gtk3"


def test_the_bus_in_the_standard_place_is_found(monkeypatch: pytest.MonkeyPatch, folder: Path, portal: str) -> None:
    del portal
    monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS", raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(folder / "services"))
    monkeypatch.setenv(VARIABLE, "")
    use_desktop_theme()
    assert os.environ[VARIABLE] == ""
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(folder))
    use_desktop_theme()
    assert os.environ[VARIABLE] == ("xdgdesktopportal" if ON_LINUX else "")


def test_a_bus_without_a_portal_changes_nothing(monkeypatch: pytest.MonkeyPatch, folder: Path) -> None:
    monkeypatch.setenv(VARIABLE, "")
    if ON_LINUX:
        with session_bus(folder, portal=False) as address:
            monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", address)
            use_desktop_theme()
    assert os.environ[VARIABLE] == ""


def test_a_bus_that_does_not_answer_changes_nothing(monkeypatch: pytest.MonkeyPatch, folder: Path) -> None:
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", f"unix:path={folder / 'absent'}")
    monkeypatch.setenv(VARIABLE, "")
    use_desktop_theme()
    assert os.environ[VARIABLE] == ""


def test_without_a_session_bus_nothing_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR", VARIABLE):
        monkeypatch.delenv(name, raising=False)
    use_desktop_theme()
    assert VARIABLE not in os.environ
