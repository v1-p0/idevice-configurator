# ABOUTME: Creates the Qt application and the main window from Main.qml.
# ABOUTME: Closing the window cancels the device work that still runs.
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import QLibraryInfo, QObject, QTimer
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtQml import QQmlApplicationEngine
from shiboken6 import delete, isValid

from idevice_configurator.gui.background import Background
from idevice_configurator.gui.blueprint_page import Blueprints
from idevice_configurator.gui.care import Care
from idevice_configurator.gui.controller import Controller
from idevice_configurator.gui.features import Apps, Files, Tools
from idevice_configurator.gui.manage import Manage
from idevice_configurator.gui.move_page import Move
from idevice_configurator.gui.nerd_stats import NerdStats
from idevice_configurator.gui.overview_page import Overview
from idevice_configurator.gui.photo_page import Photos
from idevice_configurator.gui.preview import Preview
from idevice_configurator.gui.profile_editor import ProfileEditor
from idevice_configurator.gui.update_page import Update
from idevice_configurator.gui.viewer import Viewer
from idevice_configurator.windows_app import set_taskbar_name

MAIN_QML = Path(__file__).with_name("Main.qml")
APP_ICON = Path(__file__).with_name("app-icon.svg")
POLL_INTERVAL_MS = 2000
PORTAL = "org.freedesktop.portal.Desktop"


class Window:
    def __init__(self, notices: Sequence[str] = ()) -> None:
        self._background = Background()
        self.controller = Controller(self._background)
        self._engine = QQmlApplicationEngine()
        self.preview = Preview(self.controller)
        self.overview = Overview(self.controller)
        self.apps = Apps(self.controller)
        self.files = Files(self.controller)
        self.photos = Photos(self.controller, self.preview)
        self.tools = Tools(self.controller)
        self.manage = Manage(self.controller)
        self.care = Care(self.controller)
        self.viewer = Viewer(self.controller, self.preview)
        self.editor = ProfileEditor(self.controller)
        self.blueprints = Blueprints(self.controller, self.manage, self.editor)
        self.move = Move(self.controller)
        self.update = Update(self.controller)
        self.nerd = NerdStats(self.controller)
        names = (
            "controller",
            "preview",
            "overview",
            "apps",
            "files",
            "photos",
            "tools",
            "manage",
            "care",
            "viewer",
            "editor",
            "blueprints",
            "move",
            "update",
            "nerd",
        )
        notice = {"startNotice": "\n\n".join(notices)}
        self._engine.setInitialProperties({name: getattr(self, name) for name in names} | notice)
        self._engine.load(MAIN_QML)
        if not self._engine.rootObjects():
            self._background.close()
            raise RuntimeError(f"Qt could not load {MAIN_QML}")
        self.root: QObject = self._engine.rootObjects()[0]
        # The taskbar of Windows asks for the icon while the pages load, and gets no answer. Tell it again after that.
        QTimer.singleShot(0, set_icon)
        self.controller.refresh()
        self._timer = QTimer()
        self._timer.timeout.connect(self.controller.poll)
        self._timer.start(POLL_INTERVAL_MS)

    def close(self) -> None:
        self._timer.stop()
        self.tools.stopLog()
        self.tools.stopScreen()
        self.photos.stopThumbnails()
        self.apps.stop()
        self.overview.stop()
        self.nerd.stop()
        self.preview.close()
        self.viewer.close()
        self._background.close()
        # Python would destroy these objects later, because they refer to each other, and on the thread that its garbage
        # collector interrupts. On another thread, Qt can then wait for this one for ever.
        # The window must go before the controller, or its bindings read a deleted object. The engine owns it.
        delete(self._engine)
        for item in [value for value in vars(self).values() if isinstance(value, QObject)]:
            if isValid(item):  # an object also destroys its children
                delete(item)


def _session_bus() -> str | None:
    """The address of the bus where the programs of a desktop answer. A server has none."""
    if address := os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        return address
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    return f"unix:path={runtime}/bus" if runtime and Path(runtime, "bus").exists() else None


def _has_portal() -> bool:
    """The portal answers for the desktop. A session can have a bus without it, and there Qt would write an error."""
    address = _session_bus()
    if address is None:
        return False
    from PySide6.QtDBus import QDBusConnection  # only Linux needs it

    name = "idevice-configurator-portal"
    bus = QDBusConnection.connectToBus(address, name)
    try:
        if not bus.isConnected():
            return False
        # A portal that did not start yet is only activatable.
        answers = (bus.interface().registeredServiceNames(), bus.interface().activatableServiceNames())
        return any(PORTAL in answer.value() for answer in answers if answer.isValid())
    finally:
        QDBusConnection.disconnectFromBus(name)


def use_desktop_theme() -> None:
    """Let Qt ask the desktop for its settings, such as the dark mode.

    A desktop can name a plugin that only the Qt of the system has. Then the app would always be light.
    """
    plugins = Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath), "platformthemes")
    wanted = os.environ.get("QT_QPA_PLATFORMTHEME")
    if sys.platform == "linux" and not (wanted and (plugins / f"libq{wanted}.so").exists()) and _has_portal():
        os.environ["QT_QPA_PLATFORMTHEME"] = "xdgdesktopportal"


def set_icon() -> None:
    QGuiApplication.setWindowIcon(QIcon(str(APP_ICON)))


def create_application(arguments: Sequence[str]) -> QGuiApplication:
    application = QGuiApplication(list(arguments))
    application.setApplicationName("idevice-configurator")
    application.setApplicationDisplayName("iDevice Configurator")
    application.setDesktopFileName("idevice-configurator")
    set_icon()
    return application


def run(arguments: Sequence[str], notices: Sequence[str]) -> int:
    use_desktop_theme()
    set_taskbar_name()
    application = create_application(arguments)
    window = Window(notices)
    status = application.exec()
    window.close()
    return status
