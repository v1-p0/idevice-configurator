# ABOUTME: The state that the window shows, and the actions that its buttons start.
# ABOUTME: Device work runs in the background. Its results return to the Qt thread through signals.
import asyncio
from collections.abc import Callable, Coroutine
from concurrent.futures import CancelledError, Future
from contextlib import suppress
from dataclasses import asdict
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

from pymobiledevice3.lockdown import TcpLockdownClient
from PySide6.QtCore import Property, QObject, Qt, QUrl, Signal, Slot

from idevice_configurator import awake, backups, device, device_tools, exports, formats, supervision
from idevice_configurator.device import Target
from idevice_configurator.errors import LOST, REPORTED, describe
from idevice_configurator.exports import Selection
from idevice_configurator.gui import settings
from idevice_configurator.gui.background import Background

RECONNECT_SECONDS = 20
CONNECTING = "Reading the device. Unlock it, and tap Trust if it asks."
BACKUP_CANCELLED = (
    "Backup cancelled. The files in the backup folder can be incomplete. Make a new backup before you use them."
)


async def read_device(target: Target) -> dict[str, Any]:
    async with device.connect(target.udid, host=target.host) as lockdown:
        status = await supervision.status(lockdown)
        encrypted = await backups.will_encrypt(lockdown)
        wifi = await lockdown.get_enable_wifi_connections()
        storage = await lockdown.get_value(domain="com.apple.disk_usage")
        try:
            battery = await device_tools.battery(lockdown)
        except REPORTED:  # an iPod or a simulator can lack the details, and the rest is still useful
            battery = {}
        values = lockdown.all_values
        model = device_tools.model_name(lockdown)
    supervisor = f"Supervised by {status.organization or 'an unnamed organization'}"
    return {
        "name": values.get("DeviceName", ""),
        "details": f"{model}, iOS {values.get('ProductVersion', '')}",
        "supervised": status.supervised,
        "supervision": supervisor if status.supervised else "Not supervised",
        "encrypted": encrypted,
        "model": values.get("ProductType", ""),
        "serial": values.get("SerialNumber", ""),
        "capacity": storage.get("TotalDataCapacity", 0),
        "available": device_tools.free_space(storage),
        "battery": battery,
        "wifi": wifi,
        # The address that answered, so the next connection needs no search.
        "host": lockdown.hostname if isinstance(lockdown, TcpLockdownClient) else None,
    }


async def read_again(target: Target) -> dict[str, Any]:
    """Read a device that was asleep. It can have another address now."""
    async with asyncio.timeout(RECONNECT_SECONDS):
        try:
            return await read_device(target)
        except LOST:
            if target.host is None:
                raise
            return await read_device(Target(target.udid))


async def allow_wifi(target: Target, allowed: bool) -> None:
    async with device.connect(target.udid, host=target.host) as lockdown:
        await lockdown.set_enable_wifi_connections(allowed)


async def back_up(target: Target, directory: Path, versions: int, progress: backups.Progress) -> Path:
    async with device.connect(target.udid, host=target.host) as lockdown:
        backup = await backups.create(lockdown, directory, progress=progress)
    if versions:
        copy = asyncio.create_task(asyncio.to_thread(backups.keep_version, backup, versions))
        # A thread cannot be cancelled. The backup is complete now, so Cancel only waits for the end of the copy.
        while not copy.done():
            with suppress(asyncio.CancelledError):
                await asyncio.wait([copy])
        copy.result()
    return backup


async def power(target: Target, action: Literal["Restart", "Shutdown"]) -> None:
    async with device.connect(target.udid, host=target.host) as lockdown:
        await device_tools.power(lockdown, action)


async def rename(target: Target, name: str) -> None:
    async with device.connect(target.udid, host=target.host) as lockdown:
        await device_tools.rename(lockdown, name)


def new_export(name: str) -> Path:
    """A path in the folder for exports, which only the user can read. The time makes it unique."""
    folder = Path.home() / "iPhone Exports"
    folder.mkdir(exist_ok=True, mode=0o700)
    return folder / f"{name} {datetime.now():%Y-%m-%d %H%M%S}"


def export(directory: Path, password: str, kind: str, suffix: str, with_files: bool, selection: Selection) -> str:
    path = new_export(f"{directory.name} {kind}")
    files = path.with_name(f"{path.name} files") if with_files else None
    output = path.with_name(path.name + suffix)
    result = exports.export(directory, password, kind, output, files, selection=selection)
    copied = f", {result.copied} files" if with_files else ""
    missing = f" ({result.missing} files are not in the backup)" if result.missing else ""
    damaged = f" ({len(result.damaged)} files are damaged)" if result.damaged else ""
    return f"Exported {result.records} records{copied}{missing}{damaged}: {output}"


# The order in the menu: first what people read, and last what programs read.
FORMAT_NAMES = {
    ".html": "Web page",
    ".pdf": "PDF",
    ".csv": "Table (CSV)",
    ".vcf": "Contacts (vCard)",
    ".ics": "Calendar (iCal)",
    ".jsonl": "Data (JSON)",
}


class Controller(QObject):
    changed = Signal()
    # Separate from `changed`, because each new list makes the backup menu select its first entry.
    backupsChanged = Signal()
    # A page that could not load because the device was asleep can load now.
    reconnected = Signal()
    # The message of an action when it starts, and how it ended.
    workStarted = Signal(str)
    workEnded = Signal(str)
    _finished = Signal(object, object)
    _progressed = Signal(int)

    def __init__(self, background: Background) -> None:
        super().__init__()
        self._background = background
        self._udids: list[str] = []
        self._udid = ""
        self._device: dict[str, Any] = {}
        self._busy = False
        self._cancellable = False
        self._cancelled = ""
        self._polling = False
        self._asleep = False
        self._reconnecting = False
        self._awake: Future[None] | None = None
        self._awake_udid = ""
        self._not_awake: set[str] = set()  # the devices that refuse to stay awake
        self._progress = 0
        self._message = ""
        self._error = ""
        self._settings = settings.load()
        self._directory = Path(self._settings.directory or Path.home() / "iPhone Backups")
        # The devices that are used without a cable, and their addresses. Without an address the network is searched.
        self._wireless: dict[str, str | None] = {}
        self._backups: list[backups.SavedBackup] = []
        self._backup_index = -1
        self._backup_chosen = False
        self._shown_udid = ""
        self._work: Future[Any] | None = None
        # The background thread emits these signals, so the slots must be queued to the Qt thread.
        self._finished.connect(self._deliver, Qt.ConnectionType.QueuedConnection)
        self.changed.connect(self._follow_awake)
        self._progressed.connect(self._set_progress, Qt.ConnectionType.QueuedConnection)

    udids = Property(list, lambda self: self._udids, notify=changed)
    udid = Property(str, lambda self: self._udid, notify=changed)
    # The stubs accept only a Python type, but QML needs the Qt type to read the keys.
    device = Property("QVariantMap", lambda self: self._device, notify=changed)  # pyright: ignore[reportArgumentType]
    busy = Property(bool, lambda self: self._busy, notify=changed)
    cancellable = Property(bool, lambda self: self._cancellable, notify=changed)
    progress = Property(int, lambda self: self._progress, notify=changed)
    message = Property(str, lambda self: self._message, notify=changed)
    failed = Property(bool, lambda self: self._message != "" and self._message == self._error, notify=changed)
    asleep = Property(bool, lambda self: self._asleep, notify=changed)
    keepAwake = Property(bool, lambda self: self._settings.keep_awake, notify=changed)
    directory = Property(str, lambda self: str(self._directory), notify=changed)

    knownDevices = Property(
        list, lambda self: [{"udid": u, "name": n} for u, n in self._settings.devices.items()], notify=changed
    )

    savedBackups = Property(list, lambda self: [asdict(item) for item in self._backups], notify=backupsChanged)
    backupIndex = Property(int, lambda self: self._backup_index, notify=backupsChanged)

    @property
    def target(self) -> Target | None:
        """The device to work on, or nothing while it is not ready or other work runs."""
        return self.address(self._udid) if self._device and not self._busy else None

    def confirmed_target(self, udid: str) -> Target | None:
        """The device for an action that destroys data. Another device can be selected while a dialog is open."""
        if udid != self._udid:
            self.show_error("Nothing was changed: the selected device is not the device that you confirmed.")
            return None
        return self.target

    @property
    def wireless(self) -> bool:
        return self._udid in self._wireless

    @property
    def awake_state(self) -> str:
        """If the selected device leaves the network when it is locked."""
        if self._awake is not None:
            return "stays awake"
        return "refuses to stay awake" if self._udid in self._not_awake else "can sleep"

    @property
    def nerd_stats(self) -> bool:
        return self._settings.nerd_stats

    @nerd_stats.setter
    def nerd_stats(self, shown: bool) -> None:
        self._settings.nerd_stats = shown
        self._save_settings()
        self.changed.emit()

    @property
    def backup(self) -> Path | None:
        """The selected saved backup."""
        return self._directory / self._backups[self._backup_index].identifier if self._backups else None

    def address(self, udid: str) -> Target:
        return Target(udid, self._wireless.get(udid))

    def report_progress(self, percent: int) -> None:
        self._progressed.emit(percent)

    def run[T](self, work: Coroutine[Any, Any, T], done: Callable[[Future[T]], None]) -> Future[T]:
        """Do `work` in the background, then call `done` on the Qt thread."""
        future = self._background.submit(work)
        future.add_done_callback(lambda future: self._finished.emit(future, done))
        return future

    def stop(self, work: Future[Any]) -> None:
        self._background.cancel(work)

    def show(self, message: str) -> None:
        self._message = message
        self.changed.emit()

    def show_error(self, message: str) -> None:
        """The message counts as an error until another one replaces it."""
        self._error = message
        self.show(message)

    @Slot(object, object)
    def _deliver(self, future: Future[Any], done: Callable[[Future[Any]], None]) -> None:
        done(future)

    def start[T](
        self,
        message: str,
        work: Coroutine[Any, Any, T],
        done: Callable[[T], None],
        *,
        cancelled: str = "",
        end: Callable[[], None] = lambda: None,
    ) -> None:
        """Do `work` while the window shows `message` and its other actions are off.

        The user can cancel it if there is a message for that, `cancelled`. `end` runs also after an error.
        """
        if self._busy:
            work.close()  # a second click, before the window has switched its buttons off
            return
        self._busy, self._cancellable, self._message = True, cancelled != "", message
        self._cancelled = cancelled
        self.workStarted.emit(message)
        self.changed.emit()
        self._work = self.run(work, lambda future: self._finish(future, done, end))

    def _finish[T](self, future: Future[T], done: Callable[[T], None], end: Callable[[], None]) -> None:
        self._busy = self._cancellable = False
        error = None if future.cancelled() else future.exception()
        self.workEnded.emit("cancelled" if future.cancelled() else type(error).__name__ if error else "done")
        try:
            done(future.result())
        except CancelledError:
            self._message = self._cancelled
        except REPORTED as error:
            self._message = self._error = describe(error)
            if self._udid in self._wireless and isinstance(error, LOST):
                self._asleep = True
                self._message = self._error = self._describe_sleep()
        finally:
            end()
            self.changed.emit()

    def _describe_sleep(self) -> str:
        name = self._settings.devices.get(self._udid, "The device")
        return f"{name} is asleep or not on this network. Unlock it. The app then connects again by itself."

    @Slot()
    def _follow_awake(self) -> None:
        """Keep the selected device awake if it has no cable, from the first time that it was read."""
        udid = self._udid
        wanted = (
            self._settings.keep_awake
            and not self._asleep
            and udid == self._shown_udid
            and udid not in self._not_awake
            and self._wireless.get(udid) is not None
        )
        if self._awake is not None and (not wanted or udid != self._awake_udid):
            self.stop(self._awake)
            self._awake = None
        if wanted and self._awake is None:
            self._awake_udid = udid
            self._awake = self.run(awake.keep_awake(self.address(udid)), self._end_awake)

    def _end_awake(self, future: Future[None]) -> None:
        if future is not self._awake:  # stopped, or for another device
            return
        self._awake = None
        error = None if future.cancelled() else future.exception()
        if isinstance(error, LOST):
            self._asleep = True
            if not self._busy:  # else the running work also fails, and then shows this
                self._message = self._error = self._describe_sleep()
        elif isinstance(error, REPORTED):
            self._not_awake.add(self._awake_udid)
        elif error:
            raise error
        self.changed.emit()

    @Slot(bool)
    def setKeepAwake(self, keep: bool) -> None:
        self._settings.keep_awake = keep
        self._save_settings()
        self.changed.emit()

    @Slot(int)
    def _set_progress(self, percent: int) -> None:
        self._progress = percent
        self.changed.emit()

    @Slot()
    def refresh(self) -> None:
        if not self._busy:
            self.loadBackups()
            if not self._device:
                self._wireless.pop(self._udid, None)
            self.start("Looking for devices.", device.attached_udids(), self._show_devices)

    def _with_wireless(self, attached: list[str]) -> list[str]:
        """An attached device uses its cable, so it is no longer a wireless one."""
        self._wireless = {udid: host for udid, host in self._wireless.items() if udid not in attached}
        return [*attached, *self._wireless]

    def _show_devices(self, attached: list[str]) -> None:
        udids = self._with_wireless(attached)
        self._udids, self._message = udids, ""
        if self._udid not in udids:
            self._udid, self._device, self._asleep = "", {}, False
        if udids:
            self.select(self._udid or udids[0])

    @Slot()
    def poll(self) -> None:
        """Look for attached and removed devices without a sign in the window."""
        if not self._busy and not self._polling:
            self._polling = True
            self.run(device.attached_udids(), self._show_poll)
        if self._asleep and not self._busy and not self._reconnecting:
            self._reconnecting = True
            udid = self._udid
            self.run(read_again(self.address(udid)), lambda future: self._show_reconnect(udid, future))

    def _show_reconnect(self, udid: str, future: Future[dict[str, Any]]) -> None:
        self._reconnecting = False
        if self._busy or not self._asleep or udid != self._udid or future.cancelled():
            return
        with suppress(*REPORTED):  # still asleep: the next poll tries again
            self._show_device(future.result())
            self._asleep = False
            self._message = f"{self._device['name']} is connected."
            self.changed.emit()
            self.reconnected.emit()

    def _show_poll(self, future: Future[list[str]]) -> None:
        self._polling = False
        if self._busy or future.cancelled():
            return
        message = self._message
        try:
            udids = self._with_wireless(future.result())
        except REPORTED as error:
            udids, message = self._with_wireless([]), describe(error)
            self._error = message
        if udids == self._udids:
            return
        self._udids, self._message = udids, message
        if self._udid not in udids:
            self._udid, self._device, self._asleep = "", {}, False
            if udids:
                self.select(udids[0])
        self.changed.emit()

    @Slot(str)
    def select(self, udid: str) -> None:
        if not self._busy:
            self._udid, self._device, self._asleep = udid, {}, False
            self.start(CONNECTING, read_device(self.address(udid)), self._show_device)

    def _show_device(self, details: dict[str, Any]) -> None:
        self._device, self._message = details, ""
        if self._udid != self._shown_udid:
            self._shown_udid = self._udid
            self._backup_chosen = False
            self._prefer_own_backup()
            self.backupsChanged.emit()
        if self._udid in self._wireless:
            self._wireless[self._udid] = details["host"]
        if self._settings.devices.get(self._udid) != details["name"]:
            self._settings.devices[self._udid] = details["name"]
            self._save_settings()

    def _save_settings(self) -> None:
        try:
            settings.save(self._settings)
        except OSError as error:
            self._message = self._error = f"Cannot save the settings: {describe(error)}"

    @Slot(str, str)
    def connectWireless(self, udid: str, address: str) -> None:
        """Use a known device over the network. Without an address, search for it."""
        if not self._busy and udid not in self._udids:
            self._wireless[udid] = address.strip() or None
            self._udids = [*self._udids, udid]
            self.select(udid)

    @Slot(bool)
    def allowWifi(self, allowed: bool) -> None:
        if target := self.target:
            self.start("Changing the setting.", allow_wifi(target, allowed), lambda _: self.select(target.udid))

    @Slot(QUrl)
    def chooseDirectory(self, url: QUrl) -> None:
        self._directory = Path(url.toLocalFile())
        self._settings.directory = str(self._directory)
        self._save_settings()
        self.changed.emit()
        self.loadBackups()

    @Slot()
    def loadBackups(self) -> None:
        directory = self._directory
        self.run(asyncio.to_thread(backups.find, directory), lambda future: self._show_backups(directory, future))

    def _show_backups(self, directory: Path, future: Future[list[backups.SavedBackup]]) -> None:
        if directory != self._directory or future.cancelled():
            return
        selected = self._backups[self._backup_index].identifier if self._backups else ""
        try:
            self._backups = future.result()
        except REPORTED as error:
            self._backups = []
            self.show_error(describe(error))
        identifiers = [item.identifier for item in self._backups]
        self._backup_index = identifiers.index(selected) if selected in identifiers else min(len(identifiers), 1) - 1
        self._prefer_own_backup()
        self.backupsChanged.emit()

    def _prefer_own_backup(self) -> None:
        """Select the backup of the device, unless the user chose one. A restore must not start with a wrong one."""
        identifiers = [item.identifier for item in self._backups]
        if not self._backup_chosen and self._udid in identifiers:
            self._backup_index = identifiers.index(self._udid)

    @Slot(int)
    def selectBackup(self, index: int) -> None:
        self._backup_chosen = True
        self._backup_index = index
        self.backupsChanged.emit()

    @Slot(str, result=list)
    def exportFormats(self, kind: str) -> list[dict[str, str]]:
        available = formats.suffixes(kind)
        return [{"suffix": suffix, "name": name} for suffix, name in FORMAT_NAMES.items() if suffix in available]

    @Slot(str, result=bool)
    def exportHasDays(self, kind: str) -> bool:
        return kind in exports.WITH_DAYS

    @Slot(str, str, str, bool, str, str, str)
    def exportRecords(
        self, kind: str, password: str, suffix: str, with_files: bool, chat: str, first: str, last: str
    ) -> None:
        """Without the name of a `chat`, or without a day, the export has no such limit."""
        directory = self.backup
        try:
            days = [date.fromisoformat(day) if day else None for day in (first, last)]
        except ValueError:
            self.show_error("Write the days like 2026-12-31.")
            return
        if directory is not None and not self._busy:
            selection = Selection(chat or None, *days)
            work = asyncio.to_thread(export, directory, password, kind, suffix, with_files, selection)
            self.start(f"Exporting {kind}.", work, self._show_message)

    @Slot(str)
    def power(self, action: Literal["Restart", "Shutdown"]) -> None:
        if target := self.target:
            message = "The device restarts." if action == "Restart" else "The device switches off."
            self.start("Sending the request.", power(target, action), lambda _: self._show_message(message))

    @Slot(str)
    def rename(self, name: str) -> None:
        if target := self.target:
            self.start("Renaming the device.", rename(target, name), lambda _: self.select(target.udid))

    def _show_message(self, message: str) -> None:
        self._message = message

    @Slot(int)
    def backUp(self, versions: int) -> None:
        if target := self.target:
            self._progress = 0
            work = back_up(target, self._directory, versions, self.report_progress)
            self.start("Backing up. Keep the device connected.", work, self._show_backup, cancelled=BACKUP_CANCELLED)

    @Slot()
    def cancel(self) -> None:
        if self._cancellable:
            self._cancellable, self._message = False, "Cancelling."
            self.changed.emit()
            if self._work is not None:
                self.stop(self._work)

    def _show_backup(self, directory: Path) -> None:
        self._message = f"Backup complete: {directory}"
        self._backup_chosen = False  # the backup that was just made is now the selected one
        self.loadBackups()
