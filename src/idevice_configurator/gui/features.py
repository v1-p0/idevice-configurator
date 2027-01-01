# ABOUTME: The state and actions of the pages for apps, files and tools.
# ABOUTME: The controller runs their work, so only one action uses the device at a time.
import asyncio
import base64
import posixpath
import time
from collections import deque
from collections.abc import Callable, Coroutine
from concurrent.futures import CancelledError, Future
from contextlib import suppress
from pathlib import Path
from typing import Any

from pymobiledevice3.services.afc import AfcService
from pymobiledevice3.services.installation_proxy import InstallationProxyService
from PySide6.QtCore import Property, QObject, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication

from idevice_configurator import contacts, device, device_files, device_tools, exports, music, screen, store
from idevice_configurator.device import Target
from idevice_configurator.errors import REPORTED, describe
from idevice_configurator.gui.controller import Controller, new_export

LOG_LINES = 500
LOG_INTERVAL_MS = 250
LOG_SPEED_SECONDS = 5
SCREEN_INTERVAL_SECONDS = 0.3


def image_url(content: bytes) -> str:
    return f"data:image;base64,{base64.b64encode(content).decode()}" if content else ""


async def list_apps(target: Target) -> list[dict[str, Any]]:
    async with device.connect(target.udid, host=target.host) as lockdown, InstallationProxyService(lockdown) as service:
        apps = await service.get_apps("User")
        icons = await device_tools.icons(lockdown, apps)
    rows = [
        {
            "identifier": identifier,
            "name": str(app.get("CFBundleDisplayName") or identifier),
            "version": str(app.get("CFBundleShortVersionString", "")),
            "technical": device_tools.describe_app(app),
            "icon": image_url(icons.get(identifier, b"")),
            "documents": bool(app.get("UIFileSharingEnabled")),
        }
        for identifier, app in apps.items()
    ]
    return sorted(rows, key=lambda row: str(row["name"]).casefold())


async def app_sizes(target: Target) -> dict[str, dict[str, int]]:
    """The bytes of each app and of its data. The device needs some seconds to count them."""
    async with device.connect(target.udid, host=target.host) as lockdown, InstallationProxyService(lockdown) as service:
        apps = await service.get_apps("User", calculate_sizes=True)
    return {
        identifier: {"app": app.get("StaticDiskUsage") or 0, "data": app.get("DynamicDiskUsage") or 0}
        for identifier, app in apps.items()
    }


async def install_app(target: Target, file: Path) -> list[dict[str, Any]]:
    async with device.connect(target.udid, host=target.host) as lockdown, InstallationProxyService(lockdown) as service:
        await service.install_from_local(file)
    return await list_apps(target)


async def install_from_store(target: Target, identifier: str, file: Path) -> list[dict[str, Any]]:
    await store.download(identifier, file, purchase=True)
    return await install_app(target, file)


async def uninstall_app(target: Target, identifier: str) -> list[dict[str, Any]]:
    async with device.connect(target.udid, host=target.host) as lockdown, InstallationProxyService(lockdown) as service:
        await service.uninstall(identifier)
    return await list_apps(target)


class Feature(QObject):
    """A page. Its data belongs to one device, so it is cleared when another device is selected.

    Each page has its own signal, because PySide connects no inherited signal to a property.
    """

    def __init__(self, controller: Controller) -> None:
        super().__init__(controller)
        self._controller = controller
        self._shown_udid = ""
        controller.changed.connect(self._follow_device)

    @property
    def _target(self) -> Target | None:
        return self._controller.target

    def _follow_device(self) -> None:
        udid = str(self._controller.udid)
        if udid != self._shown_udid:
            self._shown_udid = udid
            self._clear()

    def _clear(self) -> None:
        raise NotImplementedError


class Apps(Feature):
    changed = Signal()

    def __init__(self, controller: Controller) -> None:
        super().__init__(controller)
        self._apps: list[dict[str, Any]] = []
        self._loaded = False
        self._found: list[dict[str, Any]] = []
        self._sizes: dict[str, dict[str, int]] = {}
        self._size_work: Future[dict[str, dict[str, int]]] | None = None

    # The stubs accept only a Python type, but QML needs the Qt type to read the keys.
    sizes = Property("QVariantMap", lambda self: self._sizes, notify=changed)  # pyright: ignore[reportArgumentType]
    loaded = Property(bool, lambda self: self._loaded, notify=changed)
    found = Property(list, lambda self: self._found, notify=changed)
    items = Property(list, lambda self: self._apps, notify=changed)

    def _clear(self) -> None:
        self.stop()
        self._sizes = {}
        self._apps = []
        self._loaded = False
        self.changed.emit()

    def _show(self, apps: list[dict[str, Any]]) -> None:
        self._apps = apps
        self._loaded = True
        self._controller.show("")
        self._read_sizes()
        self.changed.emit()

    def _read_sizes(self) -> None:
        """The sizes come after the list, because they take much longer."""

        def end(future: Future[dict[str, dict[str, int]]]) -> None:
            if future is not self._size_work:  # stopped, or replaced by a later one
                return
            self._size_work = None
            with suppress(*REPORTED):  # the list is useful without the sizes
                self._sizes = future.result()
            self.changed.emit()

        self.stop()
        work = app_sizes(self._controller.address(str(self._controller.udid)))
        self._size_work = self._controller.run(work, end)

    def stop(self) -> None:
        if self._size_work is not None:
            work, self._size_work = self._size_work, None
            self._controller.stop(work)

    @Slot(str)
    def explainNoDocuments(self, name: str) -> None:
        self._controller.show_error(f"{name} does not share its documents, so it cannot take files.")

    @Slot()
    def load(self) -> None:
        if target := self._target:
            self._controller.start("Reading the apps.", list_apps(target), self._show)

    @Slot(QUrl)
    def install(self, file: QUrl) -> None:
        if target := self._target:
            self._controller.start("Installing the app.", install_app(target, Path(file.toLocalFile())), self._show)

    def _show_found(self, found: list[dict[str, Any]]) -> None:
        self._found = found
        self._controller.show("" if found else "The App Store has no such app.")
        self.changed.emit()

    @Slot(str)
    def searchStore(self, term: str) -> None:
        self._controller.start("Searching the App Store.", store.search(term), self._show_found)

    @Slot(str)
    def installFromStore(self, identifier: str) -> None:
        if target := self._target:
            path = new_export(identifier)
            work = install_from_store(target, identifier, path.with_name(f"{path.name}.ipa"))
            self._controller.start("Downloading and installing the app.", work, self._show)

    @Slot(str)
    def uninstall(self, identifier: str) -> None:
        if target := self._target:
            self._controller.start("Removing the app.", uninstall_app(target, identifier), self._show)


async def list_files(target: Target, app: str | None, path: str) -> list[dict[str, Any]]:
    async with device.connect(target.udid, host=target.host) as lockdown, device_files.open_files(lockdown, app) as afc:
        return await device_files.list_folder(afc, path)


async def pull_files(target: Target, app: str | None, paths: list[str], folder: Path) -> None:
    async with device.connect(target.udid, host=target.host) as lockdown, device_files.open_files(lockdown, app) as afc:
        await device_files.pull_all(afc, paths, folder)


async def pull_file(target: Target, app: str | None, path: str, folder: Path) -> Path:
    async with device.connect(target.udid, host=target.host) as lockdown, device_files.open_files(lockdown, app) as afc:
        return await device_files.pull(afc, path, folder)


async def push_files(
    target: Target, app: str | None, files: list[Path], folder: str, *, replace: bool
) -> tuple[list[str], list[dict[str, Any]]]:
    """Copy the files, or without `replace` give the names that exist and copy nothing. Also gives the entries."""
    async with device.connect(target.udid, host=target.host) as lockdown, device_files.open_files(lockdown, app) as afc:
        existing = [] if replace else await device_files.existing(afc, files, folder)
        for file in [] if existing else files:
            await device_files.push(afc, file, folder, replace=replace)
        return existing, await device_files.list_folder(afc, folder)


async def change_files(
    target: Target, app: str | None, folder: str, change: Callable[[AfcService], Coroutine[Any, Any, None]]
) -> list[dict[str, Any]]:
    async with device.connect(target.udid, host=target.host) as lockdown, device_files.open_files(lockdown, app) as afc:
        await change(afc)
        return await device_files.list_folder(afc, folder)


def count_items(number: int) -> str:
    return "1 item" if number == 1 else f"{number} items"


class Files(Feature):
    """One folder on the device: in the media folder, or in the documents of an app."""

    changed = Signal()
    selectionChanged = Signal()
    # The names of the files that a copy to the device would replace.
    conflict = Signal(list)

    def __init__(self, controller: Controller) -> None:
        super().__init__(controller)
        # The copy that waits for the answer of the user: the app and its name, the files and the folder.
        self._waiting: tuple[str | None, str, list[Path], str] | None = None
        self._clear()

    items = Property(list, lambda self: self._entries, notify=changed)
    loaded = Property(bool, lambda self: self._loaded, notify=changed)
    path = Property(str, lambda self: self._path, notify=changed)
    app = Property(str, lambda self: self._app or "", notify=changed)
    atTop = Property(bool, lambda self: self._path == self._top, notify=changed)
    selected = Property(list, lambda self: [entry["name"] for entry in self._chosen], notify=selectionChanged)
    # A folder has no size here.
    selectedSize = Property(
        float,
        lambda self: float(sum(entry["size"] for entry in self._chosen if not entry["folder"])),
        notify=selectionChanged,
    )

    @property
    def _chosen(self) -> list[dict[str, Any]]:
        return [entry for entry in self._entries if entry["name"] in self._selection]

    def _select(self, names: set[str], last: str = "") -> None:
        self._selection, self._last = names, last
        self.selectionChanged.emit()

    @Slot(str)
    def toggle(self, name: str) -> None:
        """Select or unselect an entry. With the Shift key, select all entries from the last one to this one."""
        names = [entry["name"] for entry in self._entries]
        shift = bool(QGuiApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier)
        if shift and self._last in names:
            first, last = sorted((names.index(self._last), names.index(name)))
            self._select(self._selection | {*names[first : last + 1]}, name)
        else:
            self._select(self._selection ^ {name}, name)

    @Slot()
    def clearSelection(self) -> None:
        self._select(set())

    @Slot(str)
    def activate(self, name: str) -> None:
        """A click opens a folder and selects a file. With the Ctrl or the Shift key, it selects both."""
        keys = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
        folder = any(entry["folder"] for entry in self._entries if entry["name"] == name)
        if folder and not QGuiApplication.keyboardModifiers() & keys:
            self.openFolder(name)
        else:
            self.toggle(name)

    @property
    def _top(self) -> str:
        return "/" if self._app is None else device_files.APP_ROOT

    def _clear(self) -> None:
        self._entries: list[dict[str, Any]] = []
        self._loaded = False
        self._app: str | None = None
        self._path = "/"
        self.changed.emit()
        self._select(set())

    def _show(self, entries: list[dict[str, Any]]) -> None:
        self._entries = entries
        self._loaded = True
        self._controller.show("")
        self.changed.emit()
        self._select(set())

    def _open(self, app: str | None, path: str) -> None:
        def show(entries: list[dict[str, Any]]) -> None:
            self._app, self._path = app, path
            self._show(entries)

        if target := self._target:
            self._controller.start("Reading the folder.", list_files(target, app, path), show)

    @Slot()
    def load(self) -> None:
        self._open(self._app, self._path)

    @Slot(str)
    def openApp(self, identifier: str) -> None:
        """The documents of an app, or with an empty identifier the media folder."""
        self._open(identifier or None, device_files.APP_ROOT if identifier else "/")

    @Slot(str)
    def openFolder(self, name: str) -> None:
        self._open(self._app, posixpath.join(self._path, name))

    @Slot()
    def openParent(self) -> None:
        if self._path != self._top:
            self._open(self._app, posixpath.dirname(self._path))

    def _pull(self, path: str, folder: Path) -> None:
        if target := self._target:
            work = pull_file(target, self._app, path, folder)
            self._controller.start("Copying from the device.", work, lambda p: self._controller.show(f"Copied: {p}"))

    @Slot(str, QUrl)
    def pull(self, name: str, folder: QUrl) -> None:
        self._pull(posixpath.join(self._path, name), Path(folder.toLocalFile()))

    @Slot(QUrl)
    def pullSelected(self, folder: QUrl) -> None:
        destination = Path(folder.toLocalFile())
        paths = [posixpath.join(self._path, entry["name"]) for entry in self._chosen]

        def show(_: None) -> None:
            self._select(set())
            self._controller.show(f"Copied {count_items(len(paths))}: {destination}")

        if (target := self._target) and paths:
            work = pull_files(target, self._app, paths, destination)
            self._controller.start("Copying from the device.", work, show)

    @Slot()
    def pullPhotos(self) -> None:
        """All photos and videos. The library must be open, because an app has no camera roll."""
        if (target := self._target) and self._app is None:
            self._pull("/DCIM", new_export(f"{target.udid} photos"))

    def _push(self, app: str | None, name: str, files: list[Path], folder: str, *, replace: bool = False) -> None:
        def show(result: tuple[list[str], list[dict[str, Any]]]) -> None:
            existing, entries = result
            if existing:
                self._waiting = (app, name, files, folder)
                self._controller.show("")
                self.conflict.emit(existing)
                return
            if self._loaded and (app, folder) == (self._app, self._path):
                self._show(entries)
            self._controller.show(f"Copied {count_items(len(files))} to {name}.")

        if (target := self._target) and files:
            work = push_files(target, app, files, folder, replace=replace)
            self._controller.start("Copying to the device.", work, show)

    @Slot(list)
    def push(self, files: list[QUrl]) -> None:
        self._push(self._app, "the device", [Path(file.toLocalFile()) for file in files], self._path)

    @Slot(str, str, list)
    def pushToApp(self, identifier: str, name: str, files: list[QUrl]) -> None:
        self._push(identifier, name, [Path(file.toLocalFile()) for file in files], device_files.APP_ROOT)

    @Slot()
    def replace(self) -> None:
        """Do the copy that `conflict` was about."""
        if self._waiting is not None:
            waiting, self._waiting = self._waiting, None
            self._push(*waiting, replace=True)

    def _change(self, message: str, change: Callable[[AfcService], Coroutine[Any, Any, None]]) -> None:
        if target := self._target:
            self._controller.start(message, change_files(target, self._app, self._path, change), self._show)

    def _remove(self, names: list[str]) -> None:
        paths, app = [posixpath.join(self._path, name) for name in names], self._app
        self._change("Deleting.", lambda afc: device_files.remove(afc, paths, app))

    @Slot(str)
    def remove(self, name: str) -> None:
        self._remove([name])

    @Slot()
    def removeSelected(self) -> None:
        self._remove([entry["name"] for entry in self._chosen])

    @Slot(str)
    def makeFolder(self, name: str) -> None:
        path = self._path
        self._change("Making the folder.", lambda afc: device_files.make_folder(afc, path, name))

    @Slot(str, str)
    def rename(self, name: str, new_name: str) -> None:
        path, app = posixpath.join(self._path, name), self._app
        self._change("Renaming.", lambda afc: device_files.rename(afc, path, new_name, app))


async def follow_log(target: Target, lines: deque[str]) -> None:
    async with device.connect(target.udid, host=target.host) as lockdown:
        async for line in device_tools.log(lockdown, ""):
            lines.append(line)


async def pull_crashes(target: Target, folder: Path) -> str:
    async with device.connect(target.udid, host=target.host) as lockdown:
        unreadable = await device_tools.pull_crashes(lockdown, folder)
    return f"{folder}. Not readable: {', '.join(unreadable)}" if unreadable else str(folder)


async def save_home_screen(target: Target, file: Path) -> Path:
    async with device.connect(target.udid, host=target.host) as lockdown:
        exports.write_new_private_file(file, await device_tools.save_home_screen(lockdown))
    return file


async def restore_home_screen(target: Target, file: Path) -> None:
    content = file.read_bytes()
    async with device.connect(target.udid, host=target.host) as lockdown:
        await device_tools.restore_home_screen(lockdown, content)


async def pull_music(target: Target, folder: Path) -> str:
    async with device.connect(target.udid, host=target.host) as lockdown:
        copied, _ = await music.pull(lockdown, folder)
    return f"{copied} songs: {folder}"


async def add_contacts(target: Target, file: Path) -> str:
    content = file.read_bytes()
    async with device.connect(target.udid, host=target.host) as lockdown:
        return contacts.describe_added(*await contacts.add(lockdown, content))


async def save_contacts(target: Target, file: Path) -> Path:
    async with device.connect(target.udid, host=target.host) as lockdown:
        await contacts.save(lockdown, file)
    return file


async def follow_screen(target: Target, show: Callable[[bytes], None]) -> None:
    async with device.connect(target.udid, host=target.host) as lockdown, screen.camera(lockdown) as take:
        while True:
            show(await take())
            await asyncio.sleep(SCREEN_INTERVAL_SECONDS)


async def prepare_screen(target: Target) -> None:
    async with device.connect(target.udid, host=target.host) as lockdown:
        await screen.prepare(lockdown)


class LogLines(deque[str]):
    """The newest lines, and the number of all lines since the start of the log."""

    def __init__(self) -> None:
        super().__init__(maxlen=LOG_LINES)
        self.total = 0

    def append(self, line: str, /) -> None:
        super().append(line)
        self.total += 1


class Tools(Feature):
    screenChanged = Signal()
    screenFailed = Signal()
    _pictured = Signal(bytes)
    logChanged = Signal()

    def __init__(self, controller: Controller) -> None:
        super().__init__(controller)
        # The device thread appends, and the timer reads. A busy device logs more lines than a window can draw.
        self._lines = LogLines()
        # The time and the number of lines, for the last seconds.
        self._log_samples: deque[tuple[float, int]] = deque()
        self._log_facts = ""
        self._log = ""
        self._log_filter = ""
        self._log_work: Future[None] | None = None
        self._picture = b""
        self._screen_work: Future[None] | None = None
        # The device thread emits this signal, so the slot must be queued to the Qt thread.
        self._pictured.connect(self._show_picture, Qt.ConnectionType.QueuedConnection)
        self._timer = QTimer(self)
        self._timer.setInterval(LOG_INTERVAL_MS)
        self._timer.timeout.connect(self._show_log)

    log = Property(str, lambda self: self._log, notify=logChanged)
    logFacts = Property(str, lambda self: self._log_facts, notify=logChanged)
    logging = Property(bool, lambda self: self._log_work is not None, notify=logChanged)

    def _clear(self) -> None:
        self.stopLog()
        self.stopScreen()

    def _start(self, message: str, work: Coroutine[Any, Any, Any], done: str) -> None:
        self._controller.start(message, work, lambda result: self._controller.show(done.format(result)))

    @Slot()
    def pullMusic(self) -> None:
        if target := self._target:
            self._start("Copying the music.", pull_music(target, new_export(f"{target.udid} music")), "Copied {}")

    @Slot(QUrl)
    def addContacts(self, file: QUrl) -> None:
        if target := self._target:
            self._start("Adding the contacts.", add_contacts(target, Path(file.toLocalFile())), "{}")

    @Slot()
    def saveContacts(self) -> None:
        if target := self._target:
            path = new_export(f"{target.udid} contacts")
            self._start("Reading the contacts.", save_contacts(target, path.with_name(f"{path.name}.vcf")), "Saved: {}")

    @Slot()
    def pullCrashes(self) -> None:
        if target := self._target:
            self._start(
                "Copying the crash reports.", pull_crashes(target, new_export(f"{target.udid} crashes")), "Copied: {}"
            )

    @Slot()
    def saveHomeScreen(self) -> None:
        if target := self._target:
            path = new_export(f"{target.udid} home screen")
            work = save_home_screen(target, path.with_name(f"{path.name}.plist"))
            self._start("Saving the layout.", work, "Saved: {}")

    @Slot(QUrl)
    def restoreHomeScreen(self, file: QUrl) -> None:
        if target := self._target:
            work = restore_home_screen(target, Path(file.toLocalFile()))
            self._start("Restoring the layout.", work, "The layout is restored.")

    screen = Property(str, lambda self: image_url(self._picture), notify=screenChanged)
    showingScreen = Property(bool, lambda self: self._screen_work is not None, notify=screenChanged)

    @Slot()
    def prepareScreen(self) -> None:
        if target := self._target:
            self._start("Preparing the device. Keep it unlocked.", prepare_screen(target), "The device is ready.")

    @Slot()
    def startScreen(self) -> None:
        if (target := self._target) and self._screen_work is None:
            self._picture = b""
            self._screen_work = self._controller.run(follow_screen(target, self._pictured.emit), self._end_screen)
            self.screenChanged.emit()

    @Slot()
    def stopScreen(self) -> None:
        if self._screen_work is not None:
            self._controller.stop(self._screen_work)

    @Slot(bytes)
    def _show_picture(self, picture: bytes) -> None:
        self._picture = picture
        self.screenChanged.emit()

    @Slot()
    def saveScreen(self) -> None:
        path = new_export(f"{self._controller.property('udid')} screen")
        suffix = ".png" if self._picture.startswith(b"\x89PNG") else ".tiff"
        try:
            exports.write_new_private_file(path.with_name(path.name + suffix), self._picture)
        except REPORTED as error:
            self._controller.show_error(describe(error))
        else:
            self._controller.show(f"Saved: {path}{suffix}")

    def _end_screen(self, future: Future[None]) -> None:
        self._screen_work = None
        try:
            future.result()
        except CancelledError:
            pass
        except REPORTED as error:
            self._controller.show_error(describe(error))
            self.screenFailed.emit()
        self.screenChanged.emit()

    @Slot()
    def startLog(self) -> None:
        if (target := self._target) and self._log_work is None:
            self._lines = LogLines()
            self._log_samples.clear()
            self._log_work = self._controller.run(follow_log(target, self._lines), self._end_log)
            self._timer.start()
            self.logChanged.emit()

    @Slot()
    def stopLog(self) -> None:
        if self._log_work is not None:
            self._controller.stop(self._log_work)

    @Slot(str)
    def filterLog(self, text: str) -> None:
        self._log_filter = text
        self._show_log()

    def _show_log(self) -> None:
        # list() copies in one step, so the device thread cannot change the lines during the loop.
        log = "\n".join(line for line in list(self._lines) if self._log_filter in line)
        facts = self._count_log()
        if (log, facts) != (self._log, self._log_facts):
            self._log, self._log_facts = log, facts
            self.logChanged.emit()

    def _count_log(self) -> str:
        now, total = time.monotonic(), self._lines.total
        self._log_samples.append((now, total))
        while now - self._log_samples[0][0] > LOG_SPEED_SECONDS:
            self._log_samples.popleft()
        first, before = self._log_samples[0]
        speed = f"{(total - before) / (now - first):.0f} lines/s · " if self._log_work and now > first else ""
        return f"{speed}{total:,} lines, the last {LOG_LINES} are kept" if total else ""

    def _end_log(self, future: Future[None]) -> None:
        self._timer.stop()
        self._log_work = None
        self._show_log()
        try:
            future.result()
        except CancelledError:
            pass
        except REPORTED as error:
            self._controller.show_error(describe(error))
        self.logChanged.emit()
