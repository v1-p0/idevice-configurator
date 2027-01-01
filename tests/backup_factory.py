# ABOUTME: Builds small iOS backup directories, plain or encrypted, in the on-disk format of iOS 10.2 and later.
# ABOUTME: The encrypted form uses a real keybag, so the tests exercise the real decryption path.
import gzip
import hashlib
import json
import os
import plistlib
import sqlite3
import struct
from dataclasses import dataclass
from pathlib import Path

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.keywrap import aes_key_wrap

PROTECTION_CLASS = 3
APPLE_EPOCH_NS = 1_000_000_000


@dataclass
class BackupFile:
    domain: str
    path: str
    data: bytes


def sms_database() -> bytes:
    """An sms.db with a plain text message, one whose text is only in attributedBody, and a group chat."""
    connection = sqlite3.connect(":memory:")
    connection.executescript(
        """
        CREATE TABLE handle (ROWID INTEGER PRIMARY KEY, id TEXT);
        CREATE TABLE chat (ROWID INTEGER PRIMARY KEY, chat_identifier TEXT, display_name TEXT);
        CREATE TABLE message (ROWID INTEGER PRIMARY KEY, text TEXT, attributedBody BLOB, handle_id INTEGER,
                              date INTEGER, is_from_me INTEGER, service TEXT);
        CREATE TABLE chat_message_join (chat_id INTEGER, message_id INTEGER);
        CREATE TABLE attachment (ROWID INTEGER PRIMARY KEY, filename TEXT, transfer_name TEXT, mime_type TEXT);
        CREATE TABLE message_attachment_join (message_id INTEGER, attachment_id INTEGER);
        INSERT INTO attachment VALUES (1, '~/Library/SMS/Attachments/ab/1/dinner.jpg', 'dinner.jpg', 'image/jpeg'),
                                      (2, NULL, 'lost.jpg', 'image/jpeg');
        INSERT INTO message_attachment_join VALUES (3, 1), (3, 2);
        INSERT INTO handle VALUES (1, '+420111222333');
        INSERT INTO chat VALUES (1, '+420111222333', ''), (2, 'chat99', 'Family');
        INSERT INTO chat_message_join VALUES (1, 1), (1, 2), (2, 3);
        """
    )
    long_text = "Dobrý den " * 20
    encoded = long_text.encode()
    typed_stream = b"\x04\x0bstreamtyped\x84\x01@NSString\x01\x94\x84\x01+\x81" + struct.pack("<H", len(encoded))
    rows = [
        (1, "Hello", None, 1, 0, 0, "iMessage"),
        (2, None, typed_stream + encoded + b"\x86\x84", 0, 60 * APPLE_EPOCH_NS, 1, "iMessage"),
        (3, "Dinner?", None, 1, 120 * APPLE_EPOCH_NS, 0, "SMS"),
    ]
    connection.executemany("INSERT INTO message VALUES (?, ?, ?, ?, ?, ?, ?)", rows)
    connection.commit()
    data = bytearray(connection.serialize())
    connection.close()
    data[18:20] = b"\x02\x02"  # a real sms.db is in WAL mode
    return bytes(data)


def without_dates(database: bytes, table: str, column: str) -> bytes:
    """The same database with no date in its first row."""
    data = bytearray(database)
    data[18:20] = b"\x01\x01"  # an in-memory database cannot be in WAL mode
    connection = sqlite3.connect(":memory:")
    connection.deserialize(bytes(data))
    connection.execute(f"UPDATE {table} SET {column} = NULL WHERE rowid = 1")  # noqa: S608
    connection.commit()
    changed = connection.serialize()
    connection.close()
    return changed


def contacts_database() -> bytes:
    """An AddressBook.sqlitedb with a person who has two numbers and an email address, and a company."""
    connection = sqlite3.connect(":memory:")
    connection.executescript(
        """
        CREATE TABLE ABPerson (ROWID INTEGER PRIMARY KEY, First TEXT, Last TEXT, Organization TEXT);
        CREATE TABLE ABMultiValue (UID INTEGER PRIMARY KEY, record_id INTEGER, property INTEGER, value TEXT);
        INSERT INTO ABPerson VALUES (1, 'Jana', 'Nováková', NULL), (2, NULL, NULL, 'Example Ltd');
        INSERT INTO ABMultiValue VALUES (1, 1, 3, '+420111222333'), (2, 1, 3, '+420444555666'),
                                        (3, 1, 4, 'jana@example.com'), (4, 1, 5, NULL);
        """
    )
    data = connection.serialize()
    connection.close()
    return data


def calls_database() -> bytes:
    """A CallHistory.storedata with an answered, an outgoing and a missed call. One address is a blob."""
    connection = sqlite3.connect(":memory:")
    connection.execute(
        "CREATE TABLE ZCALLRECORD (Z_PK INTEGER PRIMARY KEY, ZADDRESS, ZDATE REAL, ZDURATION REAL,"
        " ZORIGINATED INTEGER, ZANSWERED INTEGER)"
    )
    rows = [
        (1, "+420111222333", 0.0, 61.5, 0, 1),
        (2, b"+420444555666", 60.0, 5.0, 1, 0),
        (3, None, 120.0, 0.0, 0, 0),
    ]
    connection.executemany("INSERT INTO ZCALLRECORD VALUES (?, ?, ?, ?, ?, ?)", rows)
    connection.commit()
    data = connection.serialize()
    connection.close()
    return data


def _database(script: str) -> bytes:
    connection = sqlite3.connect(":memory:")
    connection.executescript(script)
    data = connection.serialize()
    connection.close()
    return data


def _note_body(text: str) -> bytes:
    """The gzipped protobuf of a note: the text is field 2, in field 3, in field 2."""

    def field(number: int, content: bytes) -> bytes:
        size, length = len(content), b""
        while size > 0x7F:
            length, size = length + bytes([size & 0x7F | 0x80]), size >> 7
        return bytes([number << 3 | 2]) + length + bytes([size]) + content

    return gzip.compress(b"\x08\x00" + field(2, b"\x08\x00" + field(3, field(2, text.encode()))))


NOTE_TEXT = "Shopping\n" + "Mléko, chléb\n" * 20


def app_files() -> list[BackupFile]:
    """The databases of WhatsApp, Notes, Voicemail, Voice Memos, Safari and Calendar, and the files they name."""
    whatsapp = "AppDomainGroup-group.net.whatsapp.WhatsApp.shared"
    memos = "AppDomainGroup-group.com.apple.VoiceMemos.shared"
    return [
        BackupFile("MediaDomain", "Library/SMS/Attachments/ab/1/dinner.jpg", b"dinner"),
        BackupFile(whatsapp, "Message/Media/1@s.whatsapp.net/a.jpg", b"whatsapp photo"),
        BackupFile(
            whatsapp,
            "ChatStorage.sqlite",
            _database("""
        CREATE TABLE ZWACHATSESSION (Z_PK INTEGER PRIMARY KEY, ZPARTNERNAME, ZCONTACTJID);
        CREATE TABLE ZWAGROUPMEMBER (Z_PK INTEGER PRIMARY KEY, ZMEMBERJID, ZCONTACTNAME);
        CREATE TABLE ZWAMEDIAITEM (Z_PK INTEGER PRIMARY KEY, ZMESSAGE INTEGER, ZMEDIALOCALPATH);
        CREATE TABLE ZWAMESSAGE (Z_PK INTEGER PRIMARY KEY, ZTEXT, ZMESSAGEDATE REAL, ZISFROMME INTEGER, ZFROMJID,
                                 ZCHATSESSION INTEGER, ZGROUPMEMBER INTEGER);
        INSERT INTO ZWACHATSESSION VALUES (1, 'Jana', '420111222333@s.whatsapp.net'), (2, 'Family', '1-2@g.us');
        INSERT INTO ZWAGROUPMEMBER VALUES (1, '420444555666@s.whatsapp.net', 'Petr');
        INSERT INTO ZWAMESSAGE VALUES (1, 'Ahoj', 0, 0, '420111222333@s.whatsapp.net', 1, NULL),
                                      (2, NULL, 60, 1, NULL, 1, NULL), (3, 'Hi all', 120, 0, '1-2@g.us', 2, 1);
        INSERT INTO ZWAMEDIAITEM VALUES (1, 2, 'Media/1@s.whatsapp.net/a.jpg');
    """),
        ),
        BackupFile("AppDomainGroup-group.com.apple.notes", "NoteStore.sqlite", notes_database()),
        BackupFile("HomeDomain", "Library/Voicemail/7.amr", b"voicemail audio"),
        BackupFile(
            "HomeDomain",
            "Library/Voicemail/voicemail.db",
            _database("""
        CREATE TABLE voicemail (ROWID INTEGER PRIMARY KEY, date INTEGER, sender TEXT, duration INTEGER,
                                trashed_date INTEGER);
        INSERT INTO voicemail VALUES (7, 978307200, '+420111222333', 12, 0);
    """),
        ),
        BackupFile(memos, "Recordings/20250101 100000.m4a", b"memo audio"),
        BackupFile(
            memos,
            "Recordings/CloudRecordings.db",
            _database("""
        CREATE TABLE ZCLOUDRECORDING (Z_PK INTEGER PRIMARY KEY, ZDATE REAL, ZDURATION REAL, ZCUSTOMLABELFORSORTING,
                                      ZPATH);
        INSERT INTO ZCLOUDRECORDING VALUES (1, 0, 3.5, 'Idea', '20250101 100000.m4a');
    """),
        ),
        BackupFile(
            "AppDomain-com.apple.mobilesafari",
            "Library/Safari/History.db",
            _database("""
        CREATE TABLE history_items (id INTEGER PRIMARY KEY, url TEXT);
        CREATE TABLE history_visits (id INTEGER PRIMARY KEY, history_item INTEGER, visit_time REAL, title TEXT);
        INSERT INTO history_items VALUES (1, 'https://example.com/');
        INSERT INTO history_visits VALUES (1, 1, 0, 'Example');
    """),
        ),
        BackupFile(
            "HomeDomain",
            "Library/Safari/Bookmarks.db",
            _database("""
        CREATE TABLE bookmarks (id INTEGER PRIMARY KEY, parent INTEGER, title TEXT, url TEXT);
        INSERT INTO bookmarks VALUES (0, NULL, 'Root', ''), (1, 0, 'Work', ''), (2, 1, 'Example', 'https://example.com/');
    """),
        ),
        BackupFile(
            "HomeDomain",
            "Library/Calendar/Calendar.sqlitedb",
            _database("""
        CREATE TABLE Calendar (ROWID INTEGER PRIMARY KEY, title TEXT);
        CREATE TABLE Location (ROWID INTEGER PRIMARY KEY, title TEXT);
        CREATE TABLE CalendarItem (ROWID INTEGER PRIMARY KEY, summary TEXT, description TEXT, start_date REAL,
                                   end_date REAL, all_day INTEGER, calendar_id INTEGER, location_id INTEGER);
        INSERT INTO Calendar VALUES (1, 'Home');
        INSERT INTO Location VALUES (1, 'Prague, Old Town');
        INSERT INTO CalendarItem VALUES (1, 'Dentist', 'Bring; card', 0, 3600, 0, 1, 1), 
            (2, 'Holiday', NULL, 86400, 172799, 1, 1, NULL);
    """),
        ),
    ]


PASS_FOLDER = "Library/Passes/Cards/abc=.pkpass"


def reminders_database() -> bytes:
    return _database("""
        CREATE TABLE ZREMCDREMINDER (Z_PK INTEGER PRIMARY KEY, ZCREATIONDATE REAL, ZDUEDATE REAL,
            ZCOMPLETIONDATE REAL, ZTITLE, ZNOTES, ZCOMPLETED INTEGER, ZFLAGGED INTEGER, ZMARKEDFORDELETION INTEGER);
        INSERT INTO ZREMCDREMINDER VALUES (1, 0, 60, NULL, 'Buy milk', 'Two litres', 0, 1, 0),
            (2, 0, NULL, 120, 'Call Jana', NULL, 1, 0, 0), (3, 0, NULL, NULL, 'Deleted', NULL, 0, 0, 1);
    """)


def reminder_and_wallet_files() -> list[BackupFile]:
    """Two stores of Reminders, one per account, and a boarding pass with a picture."""
    group = "AppDomainGroup-group.com.apple.reminders"
    empty = _database(
        "CREATE TABLE ZREMCDREMINDER (Z_PK INTEGER PRIMARY KEY, ZCREATIONDATE REAL, ZDUEDATE REAL,"
        " ZCOMPLETIONDATE REAL, ZTITLE, ZNOTES, ZCOMPLETED, ZFLAGGED, ZMARKEDFORDELETION)"
    )
    details = {
        "organizationName": "Air",
        "description": "Boarding pass",
        "serialNumber": "42",
        "relevantDate": "2026-01-02T10:00+01:00",
    }
    return [
        BackupFile(group, "Container_v1/Stores/Data-1.sqlite", reminders_database()),
        BackupFile(group, "Container_v1/Stores/Data-local.sqlite", empty),
        BackupFile("HomeDomain", f"{PASS_FOLDER}/pass.json", json.dumps(details).encode()),
        BackupFile("HomeDomain", f"{PASS_FOLDER}/logo.png", b"logo"),
        BackupFile("HomeDomain", "Library/Passes/Cards/broken.pkpass/pass.json", b"{"),
    ]


def music_library() -> bytes:
    return _database("""
        CREATE TABLE item (item_pid INTEGER PRIMARY KEY, album_pid INTEGER, album_artist_pid INTEGER,
                           base_location_id INTEGER, track_number INTEGER);
        CREATE TABLE item_extra (item_pid INTEGER PRIMARY KEY, title TEXT, location TEXT);
        CREATE TABLE album (album_pid INTEGER PRIMARY KEY, album TEXT);
        CREATE TABLE album_artist (album_artist_pid INTEGER PRIMARY KEY, album_artist TEXT);
        CREATE TABLE base_location (base_location_id INTEGER PRIMARY KEY, path TEXT);
        INSERT INTO base_location VALUES (1, 'iTunes_Control/Music/F01');
        INSERT INTO album VALUES (1, '../Best of');
        INSERT INTO album_artist VALUES (1, 'AC/DC');
        INSERT INTO item VALUES (1, 1, 1, 1, 3), (2, 0, 0, 1, 0), (3, 0, 0, 0, 0);
        INSERT INTO item_extra VALUES (1, 'Thunder', 'ABCD.m4a'), (2, NULL, 'EFGH.mp3'), (3, 'In the cloud', '');
    """)


def changed(database: bytes, statement: str, *values: object) -> bytes:
    """The database after one SQL statement."""
    data = bytearray(database)
    data[18:20] = b"\x01\x01"  # an in-memory database cannot be in WAL mode
    connection = sqlite3.connect(":memory:")
    connection.deserialize(bytes(data))
    connection.execute(statement, values)
    connection.commit()
    result = connection.serialize()
    connection.close()
    return result


def notes_database() -> bytes:
    """A NoteStore.sqlite with a readable note, a locked one and a folder."""
    connection = sqlite3.connect(":memory:")
    connection.executescript(
        """
        CREATE TABLE ZICCLOUDSYNCINGOBJECT (Z_PK INTEGER PRIMARY KEY, ZTITLE1, ZTITLE2, ZFOLDER INTEGER,
            ZCREATIONDATE1 REAL, ZCREATIONDATE3 REAL, ZMODIFICATIONDATE1 REAL, ZISPASSWORDPROTECTED INTEGER);
        CREATE TABLE ZICNOTEDATA (Z_PK INTEGER PRIMARY KEY, ZNOTE INTEGER, ZDATA BLOB);
        INSERT INTO ZICCLOUDSYNCINGOBJECT VALUES (1, NULL, 'Private', NULL, NULL, NULL, NULL, NULL),
            (2, 'Shopping', NULL, 1, NULL, 0, 60, 0), (3, 'Secret', NULL, 1, 0, NULL, 60, 1);
        """
    )
    connection.execute("INSERT INTO ZICNOTEDATA VALUES (1, 2, ?), (2, 3, ?)", (_note_body(NOTE_TEXT), b"encrypted"))
    connection.commit()
    data = connection.serialize()
    connection.close()
    return data


def _encrypt(key: bytes, data: bytes) -> bytes:
    encryptor = Cipher(algorithms.AES(key), modes.CBC(bytes(16))).encryptor()
    return encryptor.update(data) + encryptor.finalize()


def _tag(name: bytes, value: bytes | int) -> bytes:
    data = struct.pack(">I", value) if isinstance(value, int) else value
    return name + struct.pack(">I", len(data)) + data


def _file_record(encryption_key: bytes | None) -> bytes:
    record: dict[str, object] = {"Size": 1}
    objects: list[object] = ["$null", record]
    if encryption_key is not None:
        record["EncryptionKey"] = plistlib.UID(2)
        objects.append({"NS.data": encryption_key})
    archive = {"$archiver": "NSKeyedArchiver", "$top": {"root": plistlib.UID(1)}, "$objects": objects}
    return plistlib.dumps(archive, fmt=plistlib.FMT_BINARY)


def create_backup(
    directory: Path, files: list[BackupFile], password: str = "", info: dict[str, object] | None = None
) -> Path:
    directory.mkdir(parents=True)
    class_key = os.urandom(32)

    def wrap(key: bytes) -> bytes:
        return struct.pack("<I", PROTECTION_CLASS) + aes_key_wrap(class_key, key)

    connection = sqlite3.connect(":memory:")
    connection.execute("CREATE TABLE Files (fileID TEXT, domain TEXT, relativePath TEXT, flags INTEGER, file BLOB)")
    for file in files:
        file_id = hashlib.sha1(f"{file.domain}-{file.path}".encode(), usedforsecurity=False).hexdigest()
        stored, key = file.data, None
        if password:
            file_key = os.urandom(32)
            padder = padding.PKCS7(128).padder()
            stored, key = _encrypt(file_key, padder.update(file.data) + padder.finalize()), wrap(file_key)
        (directory / file_id[:2]).mkdir(exist_ok=True)
        (directory / file_id[:2] / file_id).write_bytes(stored)
        row = (file_id, file.domain, file.path, 1, _file_record(key))
        connection.execute("INSERT INTO Files VALUES (?, ?, ?, ?, ?)", row)
    connection.commit()
    database = connection.serialize()
    connection.close()

    manifest: dict[str, object] = {"IsEncrypted": bool(password), "Lockdown": {"ProductVersion": "18.5"}}
    if password:
        salt, outer_salt, manifest_key = os.urandom(20), os.urandom(20), os.urandom(32)
        outer = hashlib.pbkdf2_hmac("sha256", password.encode(), outer_salt, 10, 32)
        passcode_key = hashlib.pbkdf2_hmac("sha1", outer, salt, 10, 32)
        manifest["BackupKeyBag"] = b"".join(
            [
                _tag(b"DPSL", outer_salt),
                _tag(b"DPIC", 10),
                _tag(b"SALT", salt),
                _tag(b"ITER", 10),
                _tag(b"CLAS", PROTECTION_CLASS),
                _tag(b"WRAP", 2),
                _tag(b"KTYP", 0),
                _tag(b"WPKY", aes_key_wrap(passcode_key, class_key)),
                _tag(b"UUID", os.urandom(16)),
            ]
        )
        manifest["ManifestKey"] = wrap(manifest_key)
        database = _encrypt(manifest_key, database)
    (directory / "Manifest.db").write_bytes(database)
    (directory / "Manifest.plist").write_bytes(plistlib.dumps(manifest))
    info = info or {"Device Name": "Test iPhone", "Product Version": "18.5", "Applications": {}}
    (directory / "Info.plist").write_bytes(plistlib.dumps(info))
    (directory / "Status.plist").write_bytes(plistlib.dumps({"SnapshotState": "finished"}))
    return directory
