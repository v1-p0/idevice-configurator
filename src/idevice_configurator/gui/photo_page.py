# ABOUTME: The state of the page Photos: the rows of its grid, the thumbnails, the selection and the copy.
# ABOUTME: The thumbnails have their own connection, which ends when the page needs no more of them.
import asyncio
from collections import OrderedDict, deque
from collections.abc import Callable, Sequence
from concurrent.futures import CancelledError, Future
from itertools import batched, groupby
from pathlib import Path
from typing import Any

from PySide6.QtCore import (
    Property,
    QAbstractListModel,
    QByteArray,
    QLocale,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    Qt,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import QGuiApplication

from idevice_configurator import device, device_files, photos, pictures
from idevice_configurator.device import Target
from idevice_configurator.errors import REPORTED, describe
from idevice_configurator.gui.controller import Controller
from idevice_configurator.gui.features import Feature, image_url
from idevice_configurator.gui.preview import EDGE, Preview
from idevice_configurator.photos import Copied, Photo

# The page shows fewer photos than this at the same time. If the user scrolls fast, the oldest requests are dropped.
WAITING_THUMBNAILS = 200
KEPT_THUMBNAILS = 400
WAIT_SECONDS = 0.05
IDLE_SECONDS = 5
ROLES = ("month", "title", "cells")
CANCELLED = "Copy cancelled. The files that were already copied stay in the folder."


async def find(target: Target) -> list[Photo]:
    async with (
        device.connect(target.udid, host=target.host) as lockdown,
        device_files.open_files(lockdown, None) as afc,
    ):
        return await photos.find(afc)


async def copy(target: Target, chosen: Sequence[Photo], folder: Path, progress: Callable[[int], None]) -> Copied:
    async with (
        device.connect(target.udid, host=target.host) as lockdown,
        device_files.open_files(lockdown, None) as afc,
    ):
        return await photos.copy(afc, chosen, folder, progress)


async def read_large(target: Target, photo: Photo) -> bytes:
    async with (
        device.connect(target.udid, host=target.host) as lockdown,
        device_files.open_files(lockdown, None) as afc,
    ):
        content = await photos.read_picture(afc, photo)
    return await pictures.decode(content, EDGE)


async def follow_thumbnails(target: Target, waiting: deque[str], show: Callable[[str, bytes], None]) -> None:
    """Read the thumbnails of the paths in `waiting`, the newest request first, until there are none for a while."""
    async with (
        device.connect(target.udid, host=target.host) as lockdown,
        device_files.open_files(lockdown, None) as afc,
    ):
        idle = 0.0
        while idle < IDLE_SECONDS:
            try:
                path = waiting.pop()
            except IndexError:
                await asyncio.sleep(WAIT_SECONDS)
                idle += WAIT_SECONDS
                continue
            show(path, await photos.thumbnail(afc, path))
            idle = 0.0


def describe_files(photo: Photo) -> str:
    """The technical lines below the large picture."""
    files = [f"{path}: {size:,} bytes" for path, size in photo.files.items()]
    return "\n".join([f"Taken {photo.taken:%Y-%m-%d %H:%M:%S}", *files])


class Rows(QAbstractListModel):
    """The title of each month, followed by rows of photos. Qt asks only for the visible rows."""

    def __init__(self, parent: QObject) -> None:
        super().__init__(parent)
        self._rows: list[dict[str, Any]] = []

    def show(self, shown: Sequence[Photo], columns: int) -> None:
        self.beginResetModel()
        self._rows = []
        english = QLocale(QLocale.Language.English)
        for month, members in groupby(enumerate(shown), key=lambda entry: f"{entry[1].taken:%Y-%m}"):
            entries = list(members)
            title = f"{english.monthName(entries[0][1].taken.month)} {month[:4]}"
            self._rows.append({"month": month, "title": title, "cells": []})
            for row in batched(entries, columns, strict=False):
                cells = [{"index": index, "name": photo.name, "kind": photo.kind} for index, photo in row]
                self._rows.append({"month": month, "title": "", "cells": cells})
        self.endResetModel()

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex | None = None) -> int:
        return 0 if parent is not None and parent.isValid() else len(self._rows)

    def data(self, index: QModelIndex | QPersistentModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        position = role - Qt.ItemDataRole.UserRole
        if index.isValid() and 0 <= position < len(ROLES):
            return self._rows[index.row()][ROLES[position]]
        return None

    def roleNames(self) -> dict[int, QByteArray]:
        return {Qt.ItemDataRole.UserRole + number: QByteArray(name.encode()) for number, name in enumerate(ROLES)}


class Photos(Feature):
    changed = Signal()
    selectionChanged = Signal()
    # The position of the photo in the list, and the picture as a URL.
    thumbnailReady = Signal(int, str)
    _read = Signal(str, bytes)

    def __init__(self, controller: Controller, preview: Preview) -> None:
        super().__init__(controller)
        self._preview = preview
        self._rows = Rows(self)
        self._all: list[Photo] = []
        self._shown: list[Photo] = []
        self._formats: list[tuple[str, int, int]] = []
        self._positions: dict[str, int] = {}
        self._kind = "All"
        self._columns = 1
        self._loaded = False
        self._copying = False
        self._selected: set[int] = set()
        self._last = -1
        self._thumbnails: OrderedDict[str, str] = OrderedDict()
        # The Qt thread appends, and the device thread takes the newest one.
        self._waiting: deque[str] = deque(maxlen=WAITING_THUMBNAILS)
        self._work: Future[None] | None = None
        # The device thread emits this signal, so the slot must be queued to the Qt thread.
        self._read.connect(self._keep_thumbnail, Qt.ConnectionType.QueuedConnection)

    rows = Property(QObject, lambda self: self._rows, constant=True)
    kinds = Property(list, lambda self: list(photos.KINDS), constant=True)
    kind = Property(str, lambda self: self._kind, notify=changed)
    loaded = Property(bool, lambda self: self._loaded, notify=changed)
    count = Property(int, lambda self: len(self._shown), notify=changed)
    formats = Property(
        list,
        lambda self: [{"name": name, "number": number, "size": size} for name, number, size in self._formats],
        notify=changed,
    )
    copying = Property(bool, lambda self: self._copying, notify=changed)
    selectedCount = Property(int, lambda self: len(self._selected), notify=selectionChanged)
    selectedSize = Property(
        float, lambda self: float(sum(self._shown[index].size for index in self._selected)), notify=selectionChanged
    )

    def _clear(self) -> None:
        self.stopThumbnails()
        self._preview.close()
        self._thumbnails.clear()
        self._loaded = False
        self._set([])

    def _set(self, found: list[Photo]) -> None:
        self._all = found
        self._update()

    def _update(self) -> None:
        """The positions in the list change, so the selection ends."""
        self._shown = [photo for photo in self._all if photo.kind in photos.KINDS[self._kind]]
        self._formats = photos.formats(self._shown)
        self._positions = {photo.path: index for index, photo in enumerate(self._shown)}
        self._select(set())
        self._rows.show(self._shown, self._columns)
        self.changed.emit()

    @Slot()
    def load(self) -> None:
        def show(found: list[Photo]) -> None:
            self._loaded = True
            self._controller.show("")
            self._set(found)

        if target := self._target:
            self._controller.start("Reading the photos.", find(target), show)

    @Slot(str)
    def filter(self, kind: str) -> None:
        if kind in photos.KINDS and kind != self._kind:
            self._kind = kind
            self._update()

    @Slot(int)
    def setColumns(self, columns: int) -> None:
        if columns > 0 and columns != self._columns:
            self._columns = columns
            self._rows.show(self._shown, columns)

    # The thumbnails

    @Slot(int, result=str)
    def thumbnail(self, index: int) -> str:
        """The picture if it is known. If not, `thumbnailReady` gives it later."""
        path = self._shown[index].path
        if path in self._thumbnails:
            self._thumbnails.move_to_end(path)
            return self._thumbnails[path]
        self._waiting.append(path)
        self._start_thumbnails()
        return ""

    @Slot(int)
    def enlarge(self, index: int) -> None:
        photo = self._shown[index]
        small = self._thumbnails.get(photo.path, "")
        if photo.kind == "video":
            note = "This is a video. Copy it to play it."
            self._preview.show(photo.name, small, None, note, describe_files(photo))
        elif target := self._target:
            self._preview.show(photo.name, small, read_large(target, photo), facts=describe_files(photo))

    def _start_thumbnails(self) -> None:
        if self._work is None and self._controller.udid:
            target = self._controller.address(str(self._controller.udid))
            work = follow_thumbnails(target, self._waiting, self._read.emit)
            self._work = self._controller.run(work, self._end_thumbnails)

    @Slot(str, bytes)
    def _keep_thumbnail(self, path: str, content: bytes) -> None:
        # An answer can arrive after another device or another filter was selected.
        if path in self._positions:
            self._thumbnails[path] = image_url(content)
            if len(self._thumbnails) > KEPT_THUMBNAILS:
                self._thumbnails.popitem(last=False)
            self.thumbnailReady.emit(self._positions[path], self._thumbnails[path])

    def _end_thumbnails(self, future: Future[None]) -> None:
        if future is not self._work:
            return
        self._work = None
        try:
            future.result()
        except CancelledError:
            return
        except REPORTED as error:
            self._waiting.clear()
            self._controller.show_error(f"Cannot read the thumbnails: {describe(error)}")
            return
        if self._waiting:  # a request that came while the connection ended
            self._start_thumbnails()

    def stopThumbnails(self) -> None:
        self._waiting.clear()
        if self._work is not None:
            work, self._work = self._work, None
            self._controller.stop(work)

    # The selection

    def _select(self, selected: set[int]) -> None:
        self._selected = selected
        if not selected:
            self._last = -1
        self.selectionChanged.emit()

    def _month(self, month: str) -> set[int]:
        return {index for index, photo in enumerate(self._shown) if f"{photo.taken:%Y-%m}" == month}

    @Slot(int, result=bool)
    def isSelected(self, index: int) -> bool:
        return index in self._selected

    @Slot(int)
    def toggle(self, index: int) -> None:
        """Select or unselect a photo. With the Shift key, select all photos from the last one to this one."""
        extend = bool(QGuiApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier) and self._last >= 0
        first, last = sorted((self._last, index))
        selected = self._selected | {*range(first, last + 1)} if extend else self._selected ^ {index}
        self._last = index
        self._select(selected)

    @Slot(str, result=bool)
    def monthSelected(self, month: str) -> bool:
        return bool(self._selected) and self._month(month) <= self._selected

    @Slot(str)
    def toggleMonth(self, month: str) -> None:
        members = self._month(month)
        self._select(self._selected - members if members <= self._selected else self._selected | members)

    @Slot()
    def clearSelection(self) -> None:
        self._select(set())

    @Slot(QUrl)
    def copy(self, folder: QUrl) -> None:
        destination = Path(folder.toLocalFile())

        def show(result: Copied) -> None:
            self._controller.show(photos.describe_copy(result, destination))

        def end() -> None:
            self._copying = False
            self._controller.report_progress(0)  # or the page Backup shows it for later work
            self.changed.emit()

        if (target := self._target) and self._selected:
            chosen = [self._shown[index] for index in sorted(self._selected)]
            work = copy(target, chosen, destination, self._controller.report_progress)
            self._copying = True
            self._controller.report_progress(0)
            self._controller.start("Copying the photos.", work, show, cancelled=CANCELLED, end=end)
            self.changed.emit()
