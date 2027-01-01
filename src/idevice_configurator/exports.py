# ABOUTME: Exports the records of one kind from a backup to a file, and copies the files that they name.
# ABOUTME: It prints and asks nothing, so any user interface can call it.
import os
import re
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from idevice_configurator import formats, local_time, private_files, records
from idevice_configurator.backup_reader import (
    Backup,
    contact_photos,
    people,
    read_calls,
    read_contacts,
    read_messages,
)
from idevice_configurator.errors import DamagedFileError, SupervisorError

READERS: dict[str, Callable[[Backup], Iterator[dict[str, Any]]]] = {
    "messages": read_messages,
    "whatsapp": records.read_whatsapp,
    "contacts": read_contacts,
    "calls": read_calls,
    "voicemail": records.read_voicemail,
    "voice-memos": records.read_voice_memos,
    "notes": records.read_notes,
    "calendar": records.read_calendar,
    "reminders": records.read_reminders,
    "wallet": records.read_wallet,
    "safari-history": records.read_safari_history,
    "safari-bookmarks": records.read_safari_bookmarks,
}

WITH_CHATS = ("messages", "whatsapp")
WITH_DAYS = tuple(kind for kind in READERS if kind not in ("contacts", "safari-bookmarks"))
DAY_FIELDS = ("date", "start", "modified", "created")
NO_CHAT = "No chat"
NAME_LENGTH = 50
PHOTO = "photo"  # a key of the contacts in the viewer only: the name of the picture, or nothing

STREAMS = {"/dev/stdout": 1, "/dev/stderr": 2}
STREAM = re.compile(r"/(?:dev|proc/self)/fd/(\d+)")


@dataclass(frozen=True)
class Selection:
    """The part of the records to export: one chat, and the days from `first` to the end of `last`."""

    chat: str | None = None
    first: date | None = None
    last: date | None = None


ALL = Selection()


@dataclass(frozen=True)
class Result:
    records: int
    copied: int
    missing: int
    damaged: tuple[str, ...] = ()


def write_new_private_file(path: Path, content: bytes) -> None:
    try:
        file = os.fdopen(private_files.create(path), "wb")
    except FileExistsError as error:
        raise SupervisorError(f"{path} already exists.") from error
    try:
        with file:
            file.write(content)
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def write_private_file(path: Path, content: bytes, *, replace: bool) -> None:
    name = path.as_posix()
    match = STREAM.fullmatch(name)
    number = int(match[1]) if match else STREAMS.get(name)
    if number is not None:
        # Not by its name: if the shell sends the output to a file, that would start again at the start of the file.
        with os.fdopen(os.dup(number), "wb") as stream:
            stream.write(content)
    elif path.exists() and not path.is_file() and not path.is_dir():  # a pipe or a device
        path.write_bytes(content)
    elif replace:
        private_files.replace(path, content)
    else:
        write_new_private_file(path, content)


def chat_of(record: dict[str, Any]) -> str:
    return record["chat"] or NO_CHAT


def _day(record: dict[str, Any]) -> date | None:
    """The local day of a record. A pass in Wallet has the date that its publisher wrote, which can be anything."""
    value = next((record[name] for name in DAY_FIELDS if name in record), None)
    try:
        moment = datetime.fromisoformat(str(value))
        # An event for a whole day has the same day in all time zones.
        return (moment if record.get("all_day") else local_time.convert(moment)).date()
    except ValueError, OverflowError:
        return None


def matches(record: dict[str, Any], text: str) -> bool:
    """If a value contains `text`, which has only small letters. PHOTO is a key of the viewer, not of the backup."""
    return any(text in str(value).casefold() for key, value in record.items() if key != PHOTO)


def select(records: list[dict[str, Any]], selection: Selection) -> list[dict[str, Any]]:
    if selection == ALL:
        return records
    first, last = selection.first or date.min, selection.last or date.max
    if first > last:
        raise SupervisorError("The first day is after the last day.")
    if selection.chat is not None:
        wanted = selection.chat.casefold()
        exact = [record for record in records if chat_of(record) == selection.chat]
        records = exact or [record for record in records if chat_of(record).casefold() == wanted]
        if not records:
            raise SupervisorError(f"The backup has no chat with the name {selection.chat}.")
    if selection.first or selection.last:
        records = [record for record in records if (day := _day(record)) and first <= day <= last]
    if not records:
        raise SupervisorError("No records match these days.")
    return records


def _refuse_existing(backup: Backup, names: Iterable[str], folder: Path) -> None:
    backup.refuse_existing(folder, ((domain, path) for domain, _, path in (name.partition("/") for name in names)))


def copy_files(backup: Backup, names: Iterable[str], folder: Path) -> tuple[int, int, tuple[str, ...]]:
    """Copy files of the backup below `folder`.

    Returns the numbers of copied and of missing files, and the names of the damaged ones.
    """
    copied = missing = 0
    damaged: list[str] = []
    for name in dict.fromkeys(names):
        try:
            if backup.copy(name, folder):
                copied += 1
            else:
                missing += 1
        except DamagedFileError:
            damaged.append(name)
    return copied, missing, tuple(damaged)


def export(
    directory: Path,
    password: str,
    kind: str,
    output: Path,
    files: Path | None = None,
    *,
    selection: Selection = ALL,
    replace: bool = False,
) -> Result:
    """Write one kind of record to `output`, a file that only the owner can read.

    The suffix of `output` selects the format. `files` is a folder for the attachments and recordings.
    Without `replace`, a file that exists stops the export before it writes.
    """
    formats.require_format(kind, output.suffix)
    with Backup.open(directory, password) as backup:
        found = select(list(READERS[kind](backup)), selection)
        names = [name for record in found for name in record.get("files", [])]
        if files is not None and not replace:
            _refuse_existing(backup, names, files)
        write_private_file(output, formats.render(kind, found, output.suffix), replace=replace)
        return Result(len(found), *(copy_files(backup, names, files) if files is not None else (0, 0, ())))


def find(directory: Path, password: str, kind: str, selection: Selection = ALL, text: str = "") -> list[dict[str, Any]]:
    """The records of one kind that match, for a list on the screen."""
    with Backup.open(directory, password) as backup:
        found = select(list(READERS[kind](backup)), selection)
    return [record for record in found if matches(record, text.casefold())]


def chats(records: list[dict[str, Any]]) -> dict[str, int]:
    """The number of messages in each chat, first the chat with the newest message."""
    return dict(Counter(chat_of(record) for record in reversed(records)))


def save_contact_pictures(directory: Path, password: str, folder: Path) -> int:
    """Write the picture of each contact that has one. The number keeps equal names apart."""
    with Backup.open(directory, password) as backup:
        found = contact_photos(backup)
        names = {number: contact for number, contact in people(backup) if number in found}
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    for number, contact in names.items():
        parts = (contact["first_name"], contact["last_name"], contact["organization"])
        name = re.sub(r"[^\w .-]", "_", " ".join(part for part in parts if part))[:NAME_LENGTH].lstrip(".")
        suffix = ".png" if found[number].startswith(b"\x89PNG") else ".jpg"
        write_new_private_file(folder / f"{name} {number}{suffix}".strip(), found[number])
    return len(names)
