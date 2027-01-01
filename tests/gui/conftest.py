# ABOUTME: Fixtures of the GUI tests: the Qt application and an open window.
# ABOUTME: A warning from Qt or QML fails the test, so a broken binding never passes unnoticed.
import os
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QMessageLogContext, QtMsgType, qInstallMessageHandler
from PySide6.QtGui import QGuiApplication
from simulator import SimulatedUsbmuxd

# Not setdefault: a desktop session has its own values, and the tests would open real windows there.
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_QUICK_BACKEND"] = "software"
os.environ.pop("QT_QPA_PLATFORMTHEME", None)
if sys.platform == "win32":  # off screen, Qt does not look for the fonts of Windows
    os.environ["QT_QPA_FONTDIR"] = str(Path(os.environ["SYSTEMROOT"], "Fonts"))

from driver import Driver

from idevice_configurator.gui.window import Window, create_application


@pytest.fixture(autouse=True)
def qt_messages() -> Iterator[list[str]]:
    messages: list[str] = []

    def collect(kind: QtMsgType, context: QMessageLogContext, message: str) -> None:
        del kind, context
        messages.append(message)

    qInstallMessageHandler(collect)
    yield messages
    qInstallMessageHandler(None)
    assert messages == []


@pytest.fixture(scope="session")
def application() -> QGuiApplication:
    return create_application(["test"])


@pytest.fixture
def window(application: QGuiApplication, usbmuxd: SimulatedUsbmuxd) -> Iterator[Window]:
    del application, usbmuxd
    window = Window()
    yield window
    window.close()


@pytest.fixture
def driver(window: Window) -> Driver:
    return Driver(window)
