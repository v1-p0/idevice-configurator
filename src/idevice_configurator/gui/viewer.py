# ABOUTME: Shows the records of a saved backup in the window: by chat, with a search, their pictures and their files.
# ABOUTME: The records and the keys for the pictures stay in memory until other records replace them, the password not.
import asyncio
import time
from collections import OrderedDict, deque
from collections.abc import Callable, Sequence
from concurrent.futures import CancelledError, Future, ThreadPoolExecutor
from contextlib import suppress
from datetime import datetime
from math import isfinite
from pathlib import Path
from typing import Any

from PySide6.QtCore import (
    Property,
    QAbstractListModel,
    QBuffer,
    QByteArray,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    Qt,
    Signal,
    Slot,
)
from PySide6.QtGui import QBrush, QImage, QPainter

from idevice_configurator import exports, formats, local_time, pictures
from idevice_configurator.backup_reader import Backup, contact_photos, people
from idevice_configurator.errors import REPORTED
from idevice_configurator.exports import PHOTO
from idevice_configurator.gui.controller import Controller, new_export
from idevice_configurator.gui.features import image_url
from idevice_configurator.gui.preview import EDGE, Preview

Record = dict[str, Any]
# The records, the pictures of the contacts by name, and the bytes of the databases.
type Contents = tuple[list[Record], dict[str, bytes], dict[str, int]]

CONTACTS = "contacts"
FILES = "files"  # a kind of the viewer only: all files of the backup
TITLES = ("sender", "title", "path", "address", "organization", "description", "url")
TEXTS = ("text", "notes", "link", "url")
ROLES = ("title", "text", "detail", "mine", "hasFiles", "pictures", "photo")
PICTURE = "\ufffc"  # Messages puts this character in the text at the place of a picture
SMALL_EDGE = 400
DECODERS = 3
# The page shows fewer pictures than this at the same time. If the user scrolls fast, the oldest requests are dropped.
WAITING_PICTURES = 60
KEPT_PICTURES = 200
CARD = {
    "phones": "Phone",
    "emails": "Email",
    "addresses": "Address",
    "birthday": "Birthday",
    "nickname": "Nickname",
    "notes": "Notes",
}


def _shown(key: str, value: Any) -> str:
    if value is True:
        return key.replace("_", " ")
    if isinstance(value, list):
        return ", ".join(map(str, value))  # pyright: ignore[reportUnknownArgumentType, reportUnknownVariableType]
    if key == "duration_seconds" and isinstance(value, int | float) and isfinite(value):
        return f"{round(value)} s"
    if isinstance(value, str) and value[10:11] == "T":
        try:
            return f"{local_time.convert(datetime.fromisoformat(value)):%Y-%m-%d %H:%M}"
        except ValueError, OverflowError:
            pass
    return str(value)


def row(record: Record) -> dict[str, Any]:
    """The texts of one entry in the list. What is neither the title nor the text goes to the details."""
    rest = {key: value for key, value in record.items() if value and key not in ("files", "chat", PHOTO)}
    name = " ".join(str(rest.pop(key)) for key in ("first_name", "middle_name", "last_name") if key in rest)
    title = name or next((str(rest.pop(key)) for key in TITLES if key in rest), "No title")
    if rest.get("address") == title:
        del rest["address"]
    text = next((str(rest.pop(key)) for key in TEXTS if key in rest), "")
    # Only a chat shows its pictures. The list of all files has too many.
    files: list[str] = record.get("files", []) if "chat" in record else []
    return {
        "title": title,
        "text": text.replace(PICTURE, "").strip() if PICTURE in text else text,
        "detail": " · ".join(_shown(key, value) for key, value in rest.items()),
        "mine": record.get("sender") == "me",
        "hasFiles": bool(record.get("files")),
        "pictures": [name for name in files if name.lower().endswith(pictures.SUFFIXES)],
        "photo": record.get(PHOTO, ""),
    }


def card(record: Record) -> dict[str, Any]:
    fields: list[dict[str, str]] = []
    for key, label in CARD.items():
        value = record[key]
        for item in value if isinstance(value, list) else [value] if value else []:  # pyright: ignore[reportUnknownVariableType]
            fields.append({"label": label, "value": formats.text_of(item)})
    work = ", ".join(str(record[key]) for key in ("job_title", "department", "organization") if record[key])
    name = row(record)["title"]
    return {"name": name, "work": "" if work == name else work, "photo": record[PHOTO], "fields": fields}


class RecordModel(QAbstractListModel):
    """Qt asks only for the visible entries, so a backup with many messages opens fast."""

    def __init__(self, parent: QObject) -> None:
        super().__init__(parent)
        self.records: Sequence[Record] = []

    def show(self, records: Sequence[Record]) -> None:
        self.beginResetModel()
        self.records = records
        self.endResetModel()

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex | None = None) -> int:
        return 0 if parent is not None and parent.isValid() else len(self.records)

    def data(self, index: QModelIndex | QPersistentModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        position = role - Qt.ItemDataRole.UserRole
        if index.isValid() and 0 <= position < len(ROLES):
            return row(self.records[index.row()])[ROLES[position]]
        return None

    def roleNames(self) -> dict[int, QByteArray]:
        return {Qt.ItemDataRole.UserRole + number: QByteArray(name.encode()) for number, name in enumerate(ROLES)}


def read(backup: Backup, kind: str) -> list[Record]:
    if kind == FILES:
        return [
            {"path": path, "domain": domain, "files": [f"{domain}/{path}"]} for domain, path in backup.list_files(None)
        ]
    return list(exports.READERS[kind](backup))


def round_picture(content: bytes) -> bytes:
    """The largest circle in the middle of the picture, as PNG. The pictures here come from the decoder."""
    picture = QImage.fromData(content)
    side = min(picture.width(), picture.height())
    if not side:
        return b""
    circle = QImage(side, side, QImage.Format.Format_ARGB32_Premultiplied)
    circle.fill(Qt.GlobalColor.transparent)
    painter = QPainter(circle)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(picture.copy((picture.width() - side) // 2, (picture.height() - side) // 2, side, side)))
    painter.drawEllipse(0, 0, side, side)
    painter.end()
    data = QBuffer()
    circle.save(data, "PNG")  # pyright: ignore[reportArgumentType, reportCallIssue]
    return bytes(data.data().data())


def read_people(backup: Backup) -> tuple[list[Record], dict[str, bytes]]:
    """The contacts in the order of their names, and their pictures."""
    photos = {f"{PHOTO}/{number}": content for number, content in contact_photos(backup).items()}
    contacts: list[Record] = []
    for number, contact in people(backup):
        name = f"{PHOTO}/{number}"
        contacts.append({**contact, PHOTO: name if name in photos else ""})
    return sorted(contacts, key=lambda contact: str(row(contact)["title"]).casefold()), photos


class OpenBackup:
    """A backup that stays open, to read its pictures. It has the keys, but not the password.

    SQLite allows a database only on the thread that opened it, so each open backup has its own thread.
    """

    def __init__(self, directory: Path, password: str) -> None:
        self._thread = ThreadPoolExecutor(1, thread_name_prefix="backup")
        self._entry = Backup.open(directory, password)
        self._backup: Backup | None = None

    async def do[T](self, work: Callable[[Backup], T]) -> T:
        def on_thread() -> T:
            if self._backup is None:
                self._backup = self._entry.__enter__()
            return work(self._backup)

        return await asyncio.get_running_loop().run_in_executor(self._thread, on_thread)

    async def file(self, name: str) -> bytes:
        domain, _, path = name.partition("/")
        return await self.do(lambda backup: backup.read_file(domain, path))

    def close(self) -> None:
        def on_thread() -> None:
            if self._backup is not None:
                self._entry.__exit__(None, None, None)

        self._thread.submit(on_thread)
        self._thread.shutdown(wait=False)


async def decode_pictures(
    read_file: Callable[[str], Any], waiting: deque[str], show: Callable[[str, bytes], None]
) -> None:
    """Decode the pictures with the names in `waiting`, the newest request first. A damaged one gives no content."""

    async def decode() -> None:
        while waiting:
            name = waiting.pop()
            try:
                content = await pictures.decode(await read_file(name), SMALL_EDGE)
            except REPORTED:
                content = b""
            show(name, content)

    async with asyncio.TaskGroup() as group:
        for _ in range(DECODERS):
            group.create_task(decode())


def copy(directory: Path, password: str, names: list[str]) -> str:
    folder = new_export(f"{directory.name} files")
    with Backup.open(directory, password) as backup:
        copied, missing, damaged = exports.copy_files(backup, names, folder)
    lost = f" {missing} are not in the backup." if missing else ""
    unreadable = f" {len(damaged)} are damaged." if damaged else ""
    return f"Copied {copied} of {copied + missing + len(damaged)} files: {folder}.{lost}{unreadable}"


class Viewer(QObject):
    changed = Signal()
    # Separate from `changed`, because a list in QML starts again for each new list of chats.
    groupsChanged = Signal()
    # The name of the picture in the backup, and the picture as a URL. It is empty if the picture cannot be shown.
    pictureReady = Signal(str, str)
    _decoded = Signal(object, str, bytes)

    def __init__(self, controller: Controller, preview: Preview) -> None:
        super().__init__(controller)
        self._controller = controller
        self._preview = preview
        self._kind = ""
        self._person = 0
        self._opened: OpenBackup | None = None
        self._photos: dict[str, bytes] = {}
        self._pictures: OrderedDict[str, str] = OrderedDict()
        # The Qt thread appends, and the background takes the newest one. Each view of records has its own.
        self._waiting: deque[str] = deque(maxlen=WAITING_PICTURES)
        self._work: Future[None] | None = None
        # The background emits this signal, so the slot must be queued to the Qt thread.
        self._decoded.connect(self._keep_picture, Qt.ConnectionType.QueuedConnection)
        self._backup: Path | None = None
        self._records: list[Record] = []
        self._databases: dict[str, int] = {}
        self._seconds = 0.0
        self._chats: dict[str, list[Record]] = {}
        self._group = 0
        self._search = ""
        self._model = RecordModel(self)
        controller.backupsChanged.connect(self._follow_backup)

    model = Property(QObject, lambda self: self._model, constant=True)
    count = Property(int, lambda self: len(self._model.records), notify=changed)
    groups = Property(list, lambda self: list(self._chats), notify=groupsChanged)
    group = Property(int, lambda self: self._group, notify=changed)
    loaded = Property(bool, lambda self: bool(self._records), notify=changed)
    facts = Property(str, lambda self: self._describe(), notify=changed)
    kind = Property(str, lambda self: self._kind, notify=changed)
    person = Property(int, lambda self: self._person, notify=changed)
    # The stubs accept only a Python type, but QML needs the Qt type to read the keys.
    card = Property("QVariantMap", lambda self: self._card(), notify=changed)  # pyright: ignore[reportArgumentType]

    def _follow_backup(self) -> None:
        if self._records and self._controller.backup != self._backup:
            self.close()
            self._show([])

    def close(self) -> None:
        """Forget the pictures and the keys of the backup."""
        self._waiting.clear()
        self._waiting = deque(maxlen=WAITING_PICTURES)
        self._preview.close()
        if self._work is not None:
            work, self._work = self._work, None
            self._controller.stop(work)
        if self._opened is not None:
            self._opened.close()
            self._opened = None
        self._photos = {}
        self._pictures.clear()

    def _describe(self) -> str:
        """Where the records come from."""
        if not self._records:
            return ""
        databases = [f"{name}: {size:,} bytes" for name, size in self._databases.items()]
        return "\n".join([f"{len(self._records):,} records, read in {self._seconds:.1f} s", *databases])

    def _card(self) -> dict[str, Any]:
        records = self._model.records
        return card(records[self._person]) if self._kind == CONTACTS and records else {"fields": []}

    def _show(self, records: list[Record]) -> None:
        self._records, self._group, self._search = records, 0, ""
        self._chats = {}
        # The readers sort by date, so the last message of each chat decides its place: the newest chat is first.
        for record in reversed(records):
            if "chat" in record:
                self._chats.setdefault(exports.chat_of(record), []).append(record)
        for messages in self._chats.values():
            messages.reverse()
        self.groupsChanged.emit()
        self._update()

    def _update(self) -> None:
        records = list(self._chats.values())[self._group] if self._chats else self._records
        if self._search:
            records = [record for record in records if exports.matches(record, self._search)]
        self._person = 0
        self._model.show(records)
        self.changed.emit()

    @Slot(str, str)
    def load(self, kind: str, password: str) -> None:
        directory = self._controller.backup
        if directory is None or self._controller.busy:
            return
        opened = OpenBackup(directory, password)

        started = time.monotonic()

        def read_all(backup: Backup) -> Contents:
            records, photos = read_people(backup) if kind == CONTACTS else (read(backup, kind), {})
            return records, photos, dict(backup.databases)

        def show(result: Contents) -> None:
            self.close()
            records, self._photos, self._databases = result
            self._seconds = time.monotonic() - started
            self._backup, self._kind = directory, kind
            if kind in exports.WITH_CHATS:
                self._opened = opened
            self._controller.show("" if records else "The backup has no records of this kind.")
            self._show(records)

        def end() -> None:
            if self._opened is not opened:
                opened.close()

        self._controller.start("Reading the backup.", opened.do(read_all), show, end=end)

    # The pictures

    async def _read_picture(self, opened: OpenBackup | None, photos: dict[str, bytes], name: str) -> bytes:
        return photos[name] if opened is None else await opened.file(name)

    @Slot(str, result=str)
    def picture(self, name: str) -> str:
        """The small picture if it is known. If not, `pictureReady` gives it later."""
        if name in self._pictures:
            self._pictures.move_to_end(name)
            return self._pictures[name]
        if name not in self._waiting:
            self._waiting.append(name)
        self._start_pictures()
        return ""

    def _start_pictures(self) -> None:
        if self._work is None:
            waiting, opened, photos = self._waiting, self._opened, self._photos
            work = decode_pictures(
                lambda name: self._read_picture(opened, photos, name),
                waiting,
                lambda name, content: self._decoded.emit(waiting, name, content),
            )
            self._work = self._controller.run(work, self._end_pictures)

    @Slot(object, str, bytes)
    def _keep_picture(self, waiting: deque[str], name: str, content: bytes) -> None:
        if waiting is not self._waiting:  # from a backup that is closed now
            return
        self._pictures[name] = image_url(round_picture(content) if name in self._photos else content)
        if len(self._pictures) > KEPT_PICTURES:
            self._pictures.popitem(last=False)
        self.pictureReady.emit(name, self._pictures[name])

    def _end_pictures(self, future: Future[None]) -> None:
        if future is not self._work:
            return
        self._work = None
        with suppress(CancelledError):
            future.result()
        if self._waiting:  # a request that came while the work ended
            self._start_pictures()

    @Slot(str)
    def enlarge(self, name: str) -> None:
        async def work(opened: OpenBackup) -> bytes:
            return await pictures.decode(await opened.file(name), EDGE)

        if self._opened is not None:
            small = self._pictures.get(name, "")
            self._preview.show(name.rpartition("/")[2], small, work(self._opened))

    @Slot(int)
    def selectPerson(self, index: int) -> None:
        self._person = index
        self.changed.emit()

    @Slot(int)
    def selectGroup(self, index: int) -> None:
        self._group = index
        self._update()

    @Slot(str)
    def search(self, text: str) -> None:
        if text.casefold() != self._search:
            self._search = text.casefold()
            self._update()

    @Slot(int, str)
    def copyFiles(self, index: int, password: str) -> None:
        if self._backup is not None and not self._controller.busy:
            work = asyncio.to_thread(copy, self._backup, password, self._model.records[index]["files"])
            self._controller.start("Copying the files.", work, self._controller.show)
