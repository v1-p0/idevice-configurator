# ABOUTME: The page that moves a backup of an old device to a new one, in four steps.
# ABOUTME: It remembers the chosen backup itself, because the selected device and backup change between the steps.
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from idevice_configurator import device, move
from idevice_configurator.backup_reader import read_plist
from idevice_configurator.backups import Progress
from idevice_configurator.checks import Check, failures
from idevice_configurator.device import Target
from idevice_configurator.errors import SupervisorError
from idevice_configurator.gui.controller import Controller

OLD_DEVICE, BACKUP, NEW_DEVICE, RESTORE, DONE = range(5)


async def check(target: Target, backup: Path) -> list[Check]:
    async with device.connect(target.udid, host=target.host) as lockdown:
        return await move.check(lockdown, backup)


async def restore(target: Target, backup: Path, password: str, progress: Progress) -> None:
    async with device.connect(target.udid, host=target.host) as lockdown:
        await move.restore(lockdown, backup, password, progress=progress)


def describe_backup(backup: Path) -> str:
    """The model and the iOS of the old device. The new one needs the same or a later iOS."""
    try:
        info = read_plist(backup / "Info.plist")
    except OSError, SupervisorError:
        return ""
    names = (("", "Product Type"), ("iOS ", "Product Version"), ("build ", "Build Version"))
    facts = [f"{prefix}{info[key]}" for prefix, key in names if info.get(key)]
    if isinstance(taken := info.get("Last Backup Date"), datetime):
        # A plist has the time in UTC, without a time zone.
        facts.append(f"backup of {taken.replace(tzinfo=UTC).astimezone():%Y-%m-%d %H:%M}")
    return " · ".join(facts)


class Move(QObject):
    changed = Signal()

    def __init__(self, controller: Controller) -> None:
        super().__init__(controller)
        self._controller = controller
        self._step = OLD_DEVICE
        self._old = ""
        self._backup: Path | None = None
        self._saved: dict[str, Any] = {}
        self._facts = ""
        self._checks: list[Check] = []
        self._checked = ""

    step = Property(int, lambda self: self._step, notify=changed)
    oldUdid = Property(str, lambda self: self._old, notify=changed)
    # The stubs accept only a Python type, but QML needs the Qt type to read the keys.
    checkedUdid = Property(str, lambda self: self._checked, notify=changed)
    saved = Property("QVariantMap", lambda self: self._saved, notify=changed)  # pyright: ignore[reportArgumentType]
    facts = Property(str, lambda self: self._facts, notify=changed)
    checks = Property(
        list, lambda self: [{"state": c.state.value, "text": c.text} for c in self._checks], notify=changed
    )
    # The device that passed the checks, or nothing.
    passedUdid = Property(
        str, lambda self: self._checked if self._checks and not failures(self._checks) else "", notify=changed
    )

    def _show_step(self, step: int) -> None:
        self._step = step
        self.changed.emit()

    @Slot()
    def useOldDevice(self) -> None:
        if target := self._controller.target:
            self._old = target.udid
            self._show_step(BACKUP)

    @Slot()
    def skipOldDevice(self) -> None:
        self._old = ""
        self._show_step(BACKUP)

    @Slot()
    def useBackup(self) -> None:
        self._backup = self._controller.backup
        if self._backup is not None:
            saved: list[dict[str, Any]] = self._controller.property("savedBackups")
            self._saved = saved[self._controller.property("backupIndex")]
            self._facts = describe_backup(self._backup)
            self._checks, self._checked = [], ""
            self._show_step(NEW_DEVICE)

    @Slot()
    def check(self) -> None:
        if self._backup is not None and (target := self._controller.target):

            def show(checks: list[Check]) -> None:
                self._checks, self._checked = checks, target.udid
                self._controller.show("")
                self.changed.emit()

            self._controller.start("Checking the device.", check(target, self._backup), show)

    @Slot()
    def useNewDevice(self) -> None:
        if self.property("passedUdid"):
            self._show_step(RESTORE)

    @Slot()
    def goBack(self) -> None:
        self._show_step(max(self._step - 1, OLD_DEVICE))

    @Slot()
    def startAgain(self) -> None:
        self._show_step(OLD_DEVICE)

    @Slot(str, str)
    def restore(self, udid: str, password: str) -> None:
        def finish(_: None) -> None:
            self._controller.show("Restore complete. The device restarts.")
            self._show_step(DONE)

        if self._backup is None or udid != self.property("passedUdid"):
            self._controller.show_error("Nothing was changed: this device did not pass the checks.")
        elif target := self._controller.confirmed_target(udid):
            work = restore(target, self._backup, password, self._controller.report_progress)
            self._controller.start("Restoring. Keep the device connected.", work, finish)
