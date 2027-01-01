# ABOUTME: The page that updates iOS: it looks for a newer version, checks the device, downloads and installs.
# ABOUTME: Experimental. An installation cannot be cancelled, and the window stays open until it ends.
from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QObject, Qt, Signal, Slot

from idevice_configurator import ios_update
from idevice_configurator.backups import Progress
from idevice_configurator.checks import Check, failures
from idevice_configurator.device import Target
from idevice_configurator.gui.controller import Controller
from idevice_configurator.ios_update import Firmware, Stage


async def look(target: Target, directory: Path) -> tuple[Firmware | None, list[Check], bool]:
    firmware, checks = await ios_update.look(target, directory)
    return firmware, checks, firmware is not None and (ios_update.cache() / firmware.name).is_file()


async def install(target: Target, firmware: Firmware, directory: Path, stage: Stage, progress: Progress) -> None:
    path = await ios_update.prepare(target, firmware, directory)
    await ios_update.install(target.udid, path, ios_update.cache() / "update.log", stage, progress)
    path.unlink()  # it has more than 10 GB


class Update(QObject):
    changed = Signal()
    _staged = Signal(str)

    def __init__(self, controller: Controller) -> None:
        super().__init__(controller)
        self._controller = controller
        self._firmware: Firmware | None = None
        self._checks: list[Check] = []
        self._udid = ""
        self._downloaded = False
        self._installing = False
        # The device thread emits this signal, so the slot must be queued to the Qt thread.
        self._staged.connect(controller.show, Qt.ConnectionType.QueuedConnection)

    # The device that the offer and the checks belong to.
    udid = Property(str, lambda self: self._udid, notify=changed)
    checks = Property(
        list, lambda self: [{"state": c.state.value, "text": c.text} for c in self._checks], notify=changed
    )
    ready = Property(bool, lambda self: self._downloaded and not failures(self._checks), notify=changed)
    downloaded = Property(bool, lambda self: self._downloaded, notify=changed)
    installing = Property(bool, lambda self: self._installing, notify=changed)

    def _offer(self) -> dict[str, Any]:
        item = self._firmware
        return (
            {"version": item.version, "build": item.build, "size": item.size, "file": item.name, "sha256": item.sha256}
            if item
            else {}
        )

    # The stubs accept only a Python type, but QML needs the Qt type to read the keys.
    offer = Property("QVariantMap", _offer, notify=changed)  # pyright: ignore[reportArgumentType]

    def _directory(self) -> Path:
        return Path(str(self._controller.property("directory")))

    @Slot()
    def look(self) -> None:
        if target := self._controller.target:

            def show(found: tuple[Firmware | None, list[Check], bool]) -> None:
                self._firmware, self._checks, self._downloaded = found
                self._udid = target.udid
                self._controller.show("" if self._firmware else "The device already has the newest iOS.")
                self.changed.emit()

            self._controller.start("Looking for a newer iOS.", look(target, self._directory()), show)

    @Slot()
    def download(self) -> None:
        def show(_: Path) -> None:
            self._downloaded = True
            self._controller.show("Download complete.")
            self.changed.emit()

        if self._firmware is not None:
            work = ios_update.download(self._firmware, ios_update.cache(), self._controller.report_progress)
            message = "Downloading iOS. The app checks the file at the end."
            cancelled = "The download stopped. Start it again to continue it."
            self._controller.report_progress(0)
            self._controller.start(message, work, show, cancelled=cancelled)

    @Slot(str)
    def install(self, udid: str) -> None:
        def finish(_: None) -> None:
            self._firmware, self._checks, self._downloaded = None, [], False
            self._controller.show("The update is complete. The device restarts, and can ask for its passcode.")

        def end() -> None:
            self._installing = False
            self.changed.emit()

        if self._firmware is None or udid != self._udid or not self.property("ready"):
            self._controller.show_error("Nothing was changed: this device did not pass the checks.")
        elif target := self._controller.confirmed_target(udid):
            report = self._controller.report_progress
            work = install(target, self._firmware, self._directory(), self._staged.emit, report)
            self._installing = True
            self.changed.emit()
            report(0)
            self._controller.start("Checking the device and the file.", work, finish, end=end)

    @Slot()
    def leaveRecovery(self) -> None:
        message = "The device restarts and leaves the recovery mode."
        work = ios_update.leave_recovery(ios_update.cache() / "update.log")
        self._controller.start("Looking for a device in recovery mode.", work, lambda _: self._controller.show(message))

    @Slot()
    def explainOpenWindow(self) -> None:
        self._controller.show_error("The app closes only after the installation. Do not disconnect the device.")
