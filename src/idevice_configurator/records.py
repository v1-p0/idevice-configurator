# ABOUTME: Reads the records of WhatsApp, Wallet and Apple apps such as Notes, Safari and Reminders from a backup.
# ABOUTME: Apple does not document these databases. The layouts follow the parsers of iLEAPP.
import json
import re
import zlib
from collections.abc import Iterator
from contextlib import suppress
from datetime import UTC, datetime
from typing import Any

from idevice_configurator.backup_reader import Backup, apple_time, columns, time_after
from idevice_configurator.errors import MissingDataError

WHATSAPP = "AppDomainGroup-group.net.whatsapp.WhatsApp.shared"
VOICE_MEMOS = "AppDomainGroup-group.com.apple.VoiceMemos.shared"
VOICEMAIL_FOLDER = "Library/Voicemail"
SAFARI = "AppDomain-com.apple.mobilesafari"
UNIX_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def _phone_number(jid: object) -> str | None:
    """A WhatsApp address is a number and a server. Other kinds of address stay as they are."""
    number, _, server = str(jid).partition("@")
    return f"+{number}" if server == "s.whatsapp.net" else None if jid is None else str(jid)


def read_whatsapp(backup: Backup) -> Iterator[dict[str, Any]]:
    query = """
        SELECT message.ZMESSAGEDATE, message.ZTEXT, message.ZISFROMME, message.ZFROMJID, chat.ZPARTNERNAME,
               chat.ZCONTACTJID, member.ZCONTACTNAME, member.ZMEMBERJID, media.ZMEDIALOCALPATH
        FROM ZWAMESSAGE message
        LEFT JOIN ZWACHATSESSION chat ON chat.Z_PK = message.ZCHATSESSION
        LEFT JOIN ZWAGROUPMEMBER member ON member.Z_PK = message.ZGROUPMEMBER
        LEFT JOIN ZWAMEDIAITEM media ON media.ZMESSAGE = message.Z_PK
        ORDER BY message.ZMESSAGEDATE, message.Z_PK
    """
    with backup.open_database("WhatsApp messages", (WHATSAPP, "ChatStorage.sqlite")) as database:
        for date, text, from_me, jid, chat, chat_jid, name, member_jid, media in database.execute(query):
            yield {
                "date": apple_time(date),
                "chat": chat or _phone_number(chat_jid),
                "sender": "me" if from_me else name or _phone_number(member_jid or jid),
                "text": text,
                "files": [f"{WHATSAPP}/Message/{media}"] if media else [],
            }


def _protobuf_field(data: bytes, wanted: int) -> bytes | None:
    """The first length-delimited field with this number."""
    position = 0

    def number() -> int:
        nonlocal position
        value = shift = 0
        while True:
            byte = data[position]
            position += 1
            value |= (byte & 0x7F) << shift
            shift += 7
            if byte < 0x80:
                return value

    while position < len(data):
        key = number()
        match key & 7:
            case 0:
                number()
            case 1:
                position += 8
            case 2:
                length = number()
                if key >> 3 == wanted:
                    return data[position : position + length]
                position += length
            case 5:
                position += 4
            case _:
                return None
    return None


def _note_text(data: object) -> str | None:
    if not isinstance(data, bytes):
        return None
    try:
        content: bytes | None = zlib.decompress(data, wbits=31)
        for field in (2, 3, 2):
            content = _protobuf_field(content or b"", field)
    except zlib.error, IndexError:
        return None
    return None if content is None else content.decode(errors="replace")


def read_notes(backup: Backup) -> Iterator[dict[str, Any]]:
    place = ("AppDomainGroup-group.com.apple.notes", "NoteStore.sqlite")
    with backup.open_database("notes", place) as database:
        # The creation date moved to another column with each few iOS versions.
        dates = ("ZCREATIONDATE3", "ZCREATIONDATE2", "ZCREATIONDATE1", "ZCREATIONDATE")
        present = [f"note.{name}" for name in dates if name in columns(database, "ZICCLOUDSYNCINGOBJECT")]
        # The interpolated names come from the constant above, not from the backup.
        query = f"""
            SELECT COALESCE({", ".join([*present, "NULL"])}, NULL), note.ZMODIFICATIONDATE1, folder.ZTITLE2,
                   note.ZTITLE1, body.ZDATA, note.ZISPASSWORDPROTECTED
            FROM ZICCLOUDSYNCINGOBJECT note
            JOIN ZICNOTEDATA body ON body.ZNOTE = note.Z_PK
            LEFT JOIN ZICCLOUDSYNCINGOBJECT folder ON folder.Z_PK = note.ZFOLDER
            ORDER BY note.Z_PK
        """  # noqa: S608
        for created, modified, folder, title, body, locked in database.execute(query):
            yield {
                "created": apple_time(created),
                "modified": apple_time(modified),
                "folder": folder,
                "title": title,
                "text": None if locked else _note_text(body),
                "locked": bool(locked),
            }


def read_voicemail(backup: Backup) -> Iterator[dict[str, Any]]:
    query = "SELECT ROWID, date, sender, duration, trashed_date FROM voicemail ORDER BY date, ROWID"
    with backup.open_database("voicemail", ("HomeDomain", f"{VOICEMAIL_FOLDER}/voicemail.db")) as database:
        for row, date, sender, duration, trashed in database.execute(query):
            yield {
                "date": time_after(UNIX_EPOCH, date),
                "sender": sender,
                "duration_seconds": duration,
                "deleted": bool(trashed),
                "files": [f"HomeDomain/{VOICEMAIL_FOLDER}/{row}.amr"],
            }


def read_voice_memos(backup: Backup) -> Iterator[dict[str, Any]]:
    query = "SELECT ZDATE, ZDURATION, ZCUSTOMLABELFORSORTING, ZPATH FROM ZCLOUDRECORDING ORDER BY ZDATE, Z_PK"
    with backup.open_database("voice memos", (VOICE_MEMOS, "Recordings/CloudRecordings.db")) as database:
        for date, duration, title, path in database.execute(query):
            yield {
                "date": apple_time(date),
                "title": title,
                "duration_seconds": duration,
                "files": [f"{VOICE_MEMOS}/Recordings/{path}"] if path else [],
            }


def read_safari_history(backup: Backup) -> Iterator[dict[str, Any]]:
    query = """
        SELECT visit.visit_time, visit.title, item.url FROM history_visits visit
        LEFT JOIN history_items item ON item.id = visit.history_item ORDER BY visit.visit_time, visit.id
    """
    path = "Library/Safari/History.db"
    with backup.open_database("Safari history", (SAFARI, path), ("HomeDomain", path)) as database:
        for date, title, url in database.execute(query):
            yield {"date": apple_time(date), "title": title, "url": url}


def read_safari_bookmarks(backup: Backup) -> Iterator[dict[str, Any]]:
    query = """
        SELECT folder.title, bookmark.title, bookmark.url FROM bookmarks bookmark
        LEFT JOIN bookmarks folder ON folder.id = bookmark.parent WHERE bookmark.url != '' ORDER BY bookmark.id
    """
    path = "Library/Safari/Bookmarks.db"
    with backup.open_database("Safari bookmarks", ("HomeDomain", path), (SAFARI, path)) as database:
        for folder, title, url in database.execute(query):
            yield {"folder": folder, "title": title, "url": url}


def read_calendar(backup: Backup) -> Iterator[dict[str, Any]]:
    query = """
        SELECT item.start_date, item.end_date, item.all_day, calendar.title, item.summary, location.title,
               item.description
        FROM CalendarItem item
        LEFT JOIN Calendar calendar ON calendar.ROWID = item.calendar_id
        LEFT JOIN Location location ON location.ROWID = item.location_id
        ORDER BY item.start_date, item.ROWID
    """
    with backup.open_database("calendar", ("HomeDomain", "Library/Calendar/Calendar.sqlitedb")) as database:
        for start, end, all_day, calendar, title, location, notes in database.execute(query):
            yield {
                "start": apple_time(start),
                "end": apple_time(end),
                "all_day": bool(all_day),
                "calendar": calendar,
                "title": title,
                "location": location,
                "notes": notes,
            }


def read_reminders(backup: Backup) -> Iterator[dict[str, Any]]:
    """Each account has its own store. iOS 15 and earlier use another layout, which this does not read."""
    query = """
        SELECT ZCREATIONDATE, ZDUEDATE, ZCOMPLETIONDATE, ZTITLE, ZNOTES, ZCOMPLETED, ZFLAGGED FROM ZREMCDREMINDER
        WHERE COALESCE(ZMARKEDFORDELETION, 0) = 0 ORDER BY ZCREATIONDATE, Z_PK
    """
    store = re.compile(r"(Library/Reminders/)?Container_v1/Stores/[^/]+\.sqlite")
    places = [place for place in backup.list_files(None) if store.fullmatch(place[1])]
    readable = False
    for place in places:
        with backup.open_database("reminders", place) as database:
            if not columns(database, "ZREMCDREMINDER"):
                continue
            readable = True
            for created, due, completed, title, notes, done, flagged in database.execute(query):
                yield {
                    "created": apple_time(created),
                    "due": apple_time(due),
                    "completed": apple_time(completed),
                    "title": title,
                    "notes": notes,
                    "done": bool(done),
                    "flagged": bool(flagged),
                }
    if not readable:
        raise MissingDataError("The backup has no reminders in the format of iOS 16 or later.")


def read_wallet(backup: Backup) -> Iterator[dict[str, Any]]:
    """The passes, such as tickets and loyalty cards."""
    passes: dict[str, list[tuple[str, str]]] = {}
    for domain, path in backup.list_files(None):
        folder, marker, _ = path.partition(".pkpass/")
        if marker and folder.rpartition("/")[0].endswith("Cards"):
            passes.setdefault(f"{domain}/{folder}", []).append((domain, path))
    if not passes:
        raise MissingDataError("The backup has no Wallet passes.")
    for files in passes.values():
        details: dict[str, Any] = {}
        for domain, path in files:
            if path.endswith(".pkpass/pass.json"):
                with suppress(ValueError, TypeError, RecursionError):  # the files of a damaged pass can still be copied
                    details = dict(json.loads(backup.read_file(domain, path)))
        fields = {"organization": "organizationName", "description": "description"}
        fields |= {"serial_number": "serialNumber", "date": "relevantDate"}
        yield {
            **{name: details.get(key) for name, key in fields.items()},
            "files": [f"{domain}/{path}" for domain, path in files],
        }
