# ABOUTME: The care for backups: the password of new backups, automatic backups, and the restore of a saved one.
# ABOUTME: The controller runs the work and keeps the selected backup and the backup folder.
from pathlib import Path

from PySide6.QtCore import Property, QObject, Signal, Slot

from idevice_configurator import automatic, backups, device, schedule
from idevice_configurator.device import Target
from idevice_configurator.errors import REPORTED, describe
from idevice_configurator.gui.controller import Controller


async def change_password(target: Target, old: str, new: str) -> None:
    async with device.connect(target.udid, host=target.host) as lockdown:
        await backups.change_password(lockdown, old, new)


async def restore(target: Target, backup: Path, password: str, progress: backups.Progress) -> None:
    async with device.connect(target.udid, host=target.host) as lockdown:
        await backups.restore(lockdown, backup.parent, backup.name, password, progress=progress)


async def restore_app(target: Target, backup: Path, password: str, app: str, progress: backups.Progress) -> None:
    async with device.connect(target.udid, host=target.host) as lockdown:
        await backups.restore_app(lockdown, backup.parent, backup.name, password, app, progress=progress)


class Care(QObject):
    changed = Signal()

    def __init__(self, controller: Controller) -> None:
        super().__init__(controller)
        self._controller = controller
        self._schedule = schedule.current()
        self._last_backup = ""
        self.refresh()

    schedule = Property(str, lambda self: self._schedule, notify=changed)
    kind = Property(str, lambda self: schedule.parts(self._schedule)[0], notify=changed)
    time = Property(str, lambda self: schedule.parts(self._schedule)[1], notify=changed)
    lastBackup = Property(str, lambda self: self._last_backup, notify=changed)

    @Slot()
    def refresh(self) -> None:
        """Read the result of the last automatic backup again, because another program makes it."""
        self._last_backup = automatic.describe_last(scheduled=self._schedule != "")
        self.changed.emit()

    @Slot(str, str, int)
    def setSchedule(self, kind: str, time: str, versions: int) -> None:
        """Back up the selected device on a schedule. An empty `kind` switches the automatic backups off."""
        every = schedule.calendar(kind, time)
        controller = self._controller
        target = controller.target
        try:
            if not every:
                schedule.disable()
                controller.show("Automatic backups are off.")
            elif target is not None:
                host = ["--host", target.host] if target.host else []
                keep = ["--keep", str(versions)] if versions else []
                folder = controller.property("directory")
                schedule.enable(["--udid", target.udid, *host, "backup", "create", folder, "--scheduled", *keep], every)
                controller.show("Automatic backups are on. The device must be connected, or on the same network.")
        except REPORTED as error:
            controller.show_error(describe(error))
        self._schedule = schedule.current()
        self.refresh()

    @Slot(str, str)
    def changePassword(self, old: str, new: str) -> None:
        """Switch encryption on with an empty `old`, or off with an empty `new`."""
        if target := self._controller.target:
            work = change_password(target, old, new)
            message = "Changing the encryption. Unlock the device and enter its passcode if it asks."
            self._controller.start(message, work, lambda _: self._controller.select(target.udid))

    @Slot(str, str, str, str)
    def restore(self, udid: str, identifier: str, password: str, app: str) -> None:
        """Restore a whole backup, or with an `app` only the data of that app."""
        controller, backup = self._controller, self._controller.backup
        if backup is None or backup.name != identifier:
            controller.show_error("Nothing was changed: the selected backup is not the backup that you confirmed.")
        elif target := controller.confirmed_target(udid):
            work = (
                restore_app(target, backup, password, app, controller.report_progress)
                if app
                else restore(target, backup, password, controller.report_progress)
            )
            message = "Restore complete. The device restarts."
            controller.start("Restoring. Keep the device connected.", work, lambda _: controller.show(message))
