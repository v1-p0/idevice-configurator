# ABOUTME: Reads iOS backups on disk without the device: decryption, file extraction, messages, contacts and calls.
# ABOUTME: Databases are decrypted in memory, so no plain copy stays behind in a temporary directory.
import plistlib
import re
import shutil
import sqlite3
import struct
from collections import Counter, defaultdict
from collections.abc import Callable, Generator, Iterable, Iterator
from contextlib import closing, contextmanager, suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol, Self, cast

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.keywrap import InvalidUnwrap, aes_key_unwrap
from pyiosbackup.keybag import Keybag  # pyright: ignore[reportMissingTypeStubs]
from pyiosbackup.manifest_plist import ManifestPlist  # pyright: ignore[reportMissingTypeStubs]

from idevice_configurator import private_files
from idevice_configurator.errors import DAMAGED_PLIST, DamagedFileError, MissingDataError, SupervisorError
from idevice_configurator.local_names import local

APPLE_EPOCH = datetime(2001, 1, 1, tzinfo=UTC)
REGULAR_FILE = 1
PHONE_PROPERTY, EMAIL_PROPERTY, ADDRESS_PROPERTY = 3, 4, 5
PERSON_COLUMNS = ["First", "Middle", "Last", "Nickname", "Organization", "Department", "JobTitle", "Birthday", "Note"]
ADDRESS_KEYS = {"street": "Street", "postal_code": "ZIP", "city": "City", "state": "State", "country": "Country"}
MESSAGE_SECONDS_LIMIT = 10**10  # more than 300 years as seconds, and 10 seconds as nanoseconds

MESSAGES_QUERY = """
SELECT message.ROWID, message.text, message.attributedBody, message.date, message.is_from_me, message.service,
       handle.id, chat_message_join.chat_id
FROM message
LEFT JOIN handle ON handle.ROWID = message.handle_id
LEFT JOIN chat_message_join ON chat_message_join.message_id = message.ROWID
ORDER BY message.date, message.ROWID
"""


class Decryptor(Protocol):
    def decrypt(self, data: bytes, key: bytes) -> bytes: ...
    def get_key(self, class_: int) -> bytes: ...


def apple_time(seconds: float | None) -> str | None:
    """Apple counts the seconds from 2001. A value that is not a date, as damaged data has, gives None."""
    return time_after(APPLE_EPOCH, seconds)


def time_after(start: datetime, seconds: float | None) -> str | None:
    try:
        return None if seconds is None else (start + timedelta(seconds=seconds)).isoformat()
    except OverflowError, ValueError, TypeError:
        return None


def _message_time(date: float | None) -> str | None:
    """iOS 11 and later count nanoseconds, and iOS 10 counts seconds."""
    if not isinstance(date, int) or abs(date) < MESSAGE_SECONDS_LIMIT:
        return apple_time(date)
    return apple_time(date // 1000 / 1_000_000)


def read_plist(path: Path) -> dict[str, Any]:
    try:
        content = plistlib.loads(path.read_bytes())
    except DAMAGED_PLIST as error:
        raise SupervisorError(f"The backup is damaged: {path} is not a property list.") from error
    if not isinstance(content, dict):
        raise SupervisorError(f"The backup is damaged: {path} has no settings.")
    return cast(dict[str, Any], content)


def _database_text(data: bytes) -> str:
    """An app can store text with a cut character."""
    return data.decode(errors="replace")


@contextmanager
def _decrypting(what: str) -> Generator[None]:
    """The libraries raise errors of many types for damaged keys and data. Each of them means the same."""
    try:
        yield
    except OSError, SupervisorError, MemoryError:
        raise
    except Exception as error:
        raise SupervisorError(f"The backup is damaged: {what} cannot be decrypted.") from error


def _open_database(data: bytes) -> sqlite3.Connection:
    if not data:
        raise SupervisorError("The backup is damaged: a database in it is empty.")
    # SQLite cannot open an in-memory database in WAL mode. Bytes 18 and 19 of the header select the mode.
    if data[18:20] == b"\x02\x02":
        data = data[:18] + b"\x01\x01" + data[20:]
    connection = sqlite3.connect(":memory:")
    connection.deserialize(data)
    connection.text_factory = _database_text
    return connection


def _encryption_key(record: bytes) -> bytes:
    """The wrapped key of one file, from its NSKeyedArchiver record in Manifest.db."""
    archive = plistlib.loads(record)
    objects: list[Any] = archive["$objects"]
    key: bytes | dict[str, bytes] = objects[objects[archive["$top"]["root"]]["EncryptionKey"]]
    return key if isinstance(key, bytes) else key["NS.data"]


def _place(file_id: object) -> Path:
    """Where a backup keeps a file. The identifier comes from the backup, so it must not name a file outside of it."""
    if not isinstance(file_id, str) or not re.fullmatch(r"[0-9A-Fa-f]{40}", file_id):
        raise SupervisorError("The backup is damaged: its list has a file with an invalid identifier.")
    return Path(file_id[:2], file_id)


@dataclass
class Backup:
    directory: Path
    manifest: sqlite3.Connection
    keybag: Decryptor | None
    # The databases that were read, with their domain, path and bytes.
    databases: dict[str, int] = field(default_factory=dict[str, int])

    @classmethod
    @contextmanager
    def open(cls, directory: Path, password: str) -> Generator[Self]:
        database = directory / "Manifest.db"
        if not database.is_file():
            raise SupervisorError(f"{directory} is not an iOS backup of iOS 10.2 or later: it has no Manifest.db.")
        if not is_encrypted(directory):
            del password  # the caller can keep the backup open, but not its password
            with closing(_open_database(database.read_bytes())) as manifest:
                yield cls(directory, manifest, None)
            return
        if not password:
            raise SupervisorError("The backup is encrypted and needs its password.")
        with _decrypting("the list of files"):
            plist = cast(Any, ManifestPlist).from_path(directory / "Manifest.plist")
            try:
                keybag = cast(Decryptor, cast(Any, Keybag).from_manifest(plist, password))
            except (InvalidUnwrap, UnicodeEncodeError) as error:
                raise SupervisorError("The password does not unlock the backup.") from error
            del password
            plain = keybag.decrypt(database.read_bytes(), plist.manifest_key)
        with closing(_open_database(plain)) as manifest:
            yield cls(directory, manifest, keybag)

    def _find(self, domain: str, relative_path: str) -> tuple[str, bytes] | None:
        query = "SELECT fileID, file FROM Files WHERE domain = ? AND relativePath = ? AND flags = ?"
        return self.manifest.execute(query, (domain, relative_path, REGULAR_FILE)).fetchone()

    def _read(self, file_id: str, record: bytes) -> bytes:
        data = (self.directory / _place(file_id)).read_bytes()
        if self.keybag is None:
            return data
        unpadder = padding.PKCS7(128).unpadder()
        with _decrypting(f"its file {file_id}"):
            return unpadder.update(self.keybag.decrypt(data, _encryption_key(record))) + unpadder.finalize()

    def read_file(self, domain: str, relative_path: str) -> bytes:
        row = self._find(domain, relative_path)
        if row is None:
            raise SupervisorError(f"The backup has no file {domain}/{relative_path}.")
        return self._read(*row)

    @contextmanager
    def open_database(self, what: str, *places: tuple[str, str]) -> Generator[sqlite3.Connection]:
        """The first database that exists. `places` has pairs of a domain and a path, because iOS versions differ."""
        for place in places:
            row = self._find(*place)
            if row is not None:
                content = self._read(*row)
                self.databases["/".join(place)] = len(content)
                with closing(_open_database(content)) as database:
                    yield database
                return
        raise MissingDataError(f"The backup has no {what}.")

    def copy(self, name: str, destination: Path) -> bool:
        """Copy the file `name`, a domain and a path, below `destination`. False if the backup lacks it."""
        domain, _, relative_path = name.partition("/")
        row = self._find(domain, relative_path)
        if row is None:
            return False
        try:
            data = self._read(*row)
        except (FileNotFoundError, SupervisorError) as error:
            raise DamagedFileError(f"The backup is damaged: {name} cannot be read.") from error
        self._write(destination, domain, relative_path, data)
        return True

    @staticmethod
    def _target(destination: Path, domain: str, relative_path: str) -> Path:
        root = destination.resolve()
        target = root.joinpath(local(domain), *map(local, relative_path.split("/"))).resolve()
        if relative_path.startswith("/") or not target.is_relative_to(root):
            raise SupervisorError(f"The backup names a file outside the destination: {domain}/{relative_path}")
        return target

    def refuse_existing(self, destination: Path, files: Iterable[tuple[str, str]]) -> None:
        """Stop with an error if a copy of one of the files, each a domain and a path, would replace another file."""
        for domain, relative_path in files:
            if (
                self._find(domain, relative_path)
                and (target := self._target(destination, domain, relative_path)).exists()
            ):
                raise SupervisorError(f"{target} already exists.")

    def _write(self, destination: Path, domain: str, relative_path: str, data: bytes) -> None:
        target = self._target(destination, domain, relative_path)
        destination.mkdir(parents=True, exist_ok=True, mode=0o700)
        target.parent.mkdir(parents=True, exist_ok=True)
        private_files.replace(target, data)

    def list_files(self, domain: str | None) -> Iterator[tuple[str, str]]:
        """The domain and the path of each file, in one domain or in all of them."""
        query = "SELECT domain, relativePath FROM Files WHERE flags = ? AND (? IS NULL OR domain = ?) ORDER BY 1, 2"
        # All rows at once, because a caller can stop early, and an open query would outlive the database.
        yield from self.manifest.execute(query, (REGULAR_FILE, domain, domain)).fetchall()

    def extract(self, destination: Path, domain: str | None, *, replace: bool = False) -> int:
        """Write the files of one domain, or of all of them, below `destination`. Returns their number."""
        if not replace:
            self.refuse_existing(destination, self.list_files(domain))
        query = "SELECT fileID, file, domain, relativePath FROM Files WHERE flags = ? AND (? IS NULL OR domain = ?)"
        count = 0
        for file_id, record, file_domain, relative_path in self.manifest.execute(query, (REGULAR_FILE, domain, domain)):
            self._write(destination, file_domain, relative_path, self._read(file_id, record))
            count += 1
        return count

    def write_part(self, destination: Path, domains: Iterable[str]) -> None:
        """Write a backup with only the files of `domains` to the new folder `destination`.

        The files stay encrypted, and the password stays the same.
        """
        wanted = set(domains)
        destination.mkdir(mode=0o700)
        for name in ("Info.plist", "Manifest.plist", "Status.plist"):
            shutil.copyfile(self.directory / name, destination / name)
        with closing(_open_database(self.manifest.serialize())) as manifest:
            for (domain,) in manifest.execute("SELECT DISTINCT domain FROM Files").fetchall():
                if domain not in wanted:
                    manifest.execute("DELETE FROM Files WHERE domain = ?", (domain,))
            manifest.commit()
            manifest.execute("VACUUM")  # the freed pages still hold the names of the other files
            for (file_id,) in manifest.execute("SELECT fileID FROM Files WHERE flags = ?", (REGULAR_FILE,)):
                target = destination / _place(file_id)
                target.parent.mkdir(exist_ok=True)
                (self.directory / _place(file_id)).copy(target)
            data = manifest.serialize()
        (destination / "Manifest.db").write_bytes(
            data if self.keybag is None else self._encrypt_manifest(data, self.keybag)
        )

    def _encrypt_manifest(self, data: bytes, keybag: Decryptor) -> bytes:
        """The size of a database is a multiple of its page size, so it needs no padding."""
        wrapped: bytes = plistlib.loads((self.directory / "Manifest.plist").read_bytes())["ManifestKey"]
        (protection_class,) = struct.unpack_from("<I", wrapped)
        key = aes_key_unwrap(keybag.get_key(protection_class), wrapped[4:])
        # The format fixes the vector. The key belongs to this one database.
        encryptor = Cipher(algorithms.AES(key), modes.CBC(bytes(16))).encryptor()
        return encryptor.update(data) + encryptor.finalize()


def app_domains(backup: Backup, bundle_identifier: str, groups: Iterable[str]) -> list[str]:
    """The parts of the backup with data of an app: its own, that of its extensions, and that of its `groups`."""
    exact = {f"AppDomain-{bundle_identifier}", *(f"AppDomainGroup-{group}" for group in groups)}
    extension = f"AppDomainPlugin-{bundle_identifier}."
    rows = backup.manifest.execute("SELECT DISTINCT domain FROM Files ORDER BY domain")
    found = [domain for (domain,) in rows if domain in exact or domain.startswith(extension)]
    if not found:
        raise MissingDataError(f"The backup has no data of {bundle_identifier}.")
    return found


def is_encrypted(directory: Path) -> bool:
    manifest = directory / "Manifest.plist"
    if not manifest.is_file():
        raise SupervisorError(f"{directory} is not an iOS backup: it has no Manifest.plist.")
    return bool(read_plist(manifest).get("IsEncrypted"))


def _attributed_text(body: object) -> str | None:
    """The text of a typedstream NSAttributedString, where recent iOS versions store it instead of in `text`."""
    _, marker, rest = body.partition(b"NSString") if isinstance(body, bytes) else (b"", b"", b"")
    if not marker or len(rest) < 6:
        return None
    # Five bytes of class information, then the length: one byte, or 0x81/0x82 and a wider integer.
    rest = rest[5:]
    match rest[0]:
        case 0x81 if len(rest) >= 3:
            (length,), start = struct.unpack_from("<H", rest, 1), 3
        case 0x82 if len(rest) >= 5:
            (length,), start = struct.unpack_from("<I", rest, 1), 5
        case 0x81 | 0x82:
            return None
        case short:
            length, start = short, 1
    return rest[start : start + length].decode(errors="replace")


def _day_of(seconds: object) -> str | None:
    """A birthday is the text of a number of seconds."""
    try:
        moment = apple_time(float(str(seconds)))
    except ValueError:
        return None
    return moment and moment[:10]


def columns(database: sqlite3.Connection, table: str) -> set[str]:
    return {name for (name,) in database.execute("SELECT name FROM pragma_table_info(?)", (table,))}


def people(backup: Backup) -> Iterator[tuple[int, dict[str, Any]]]:
    """The contacts, each with its number in the database."""
    values_query = "SELECT value FROM ABMultiValue WHERE record_id = ? AND property = ? AND value != '' ORDER BY UID"
    addresses_query = """
        SELECT address.UID, key.value, entry.value FROM ABMultiValue address
        JOIN ABMultiValueEntry entry ON entry.parent_id = address.UID
        JOIN ABMultiValueEntryKey key ON key.rowid = entry.key
        WHERE address.record_id = ? AND address.property = ? ORDER BY address.UID
    """
    place = ("HomeDomain", "Library/AddressBook/AddressBook.sqlitedb")
    with backup.open_database("contacts", place) as database:
        known = columns(database, "ABPerson")
        # The interpolated names come from the constant, not from the backup.
        selected = ", ".join(name if name in known else "NULL" for name in PERSON_COLUMNS)
        has_addresses = bool(columns(database, "ABMultiValueEntry"))

        def values(person: int, kind: int) -> list[str]:
            return [value for (value,) in database.execute(values_query, (person, kind))]

        def addresses(person: int) -> list[dict[str, str | None]]:
            if not has_addresses:
                return []
            found: defaultdict[int, dict[str, str]] = defaultdict(dict)
            for address, key, value in database.execute(addresses_query, (person, ADDRESS_PROPERTY)):
                found[address][key] = value
            return [{name: parts.get(key) or None for name, key in ADDRESS_KEYS.items()} for parts in found.values()]

        for person, *texts in database.execute(f"SELECT ROWID, {selected} FROM ABPerson ORDER BY ROWID"):  # noqa: S608
            details = dict(zip(PERSON_COLUMNS, texts, strict=True))
            yield (
                person,
                {
                    "first_name": details["First"],
                    "middle_name": details["Middle"],
                    "last_name": details["Last"],
                    "nickname": details["Nickname"],
                    "organization": details["Organization"],
                    "department": details["Department"],
                    "job_title": details["JobTitle"],
                    "phones": values(person, PHONE_PROPERTY),
                    "emails": values(person, EMAIL_PROPERTY),
                    "addresses": addresses(person),
                    "birthday": _day_of(details["Birthday"]),
                    "notes": details["Note"],
                },
            )


def read_contacts(backup: Backup) -> Iterator[dict[str, Any]]:
    for _, contact in people(backup):
        yield contact


def contact_photos(backup: Backup) -> dict[int, bytes]:
    """The largest picture of each contact that has one, by the number of the contact."""
    query = "SELECT record_id, data FROM ABThumbnailImage WHERE typeof(data) = 'blob' ORDER BY length(data)"
    place = ("HomeDomain", "Library/AddressBook/AddressBookImages.sqlitedb")
    # The contacts are readable without their pictures.
    with suppress(SupervisorError, sqlite3.Error, OSError), backup.open_database("pictures", place) as database:
        return dict(database.execute(query).fetchall())
    return {}


def read_calls(backup: Backup) -> Iterator[dict[str, Any]]:
    try:
        data = backup.read_file("HomeDomain", "Library/CallHistoryDB/CallHistory.storedata")
    except SupervisorError as error:
        raise SupervisorError("The backup has no call history. iOS saves it only in an encrypted backup.") from error
    query = "SELECT ZADDRESS, ZDATE, ZDURATION, ZORIGINATED, ZANSWERED FROM ZCALLRECORD ORDER BY ZDATE, Z_PK"
    with closing(_open_database(data)) as database:
        for address, date, duration, originated, answered in database.execute(query):
            yield {
                "date": apple_time(date),
                # Some iOS versions store the address as a blob.
                "address": address.decode(errors="replace") if isinstance(address, bytes) else address,
                "direction": "outgoing" if originated else "incoming",
                "answered": bool(answered),
                "duration_seconds": duration,
            }


def _address_key(address: str) -> str:
    """Equal for the ways to write one number: with spaces, and with or without the code of the country."""
    if re.search(r"[^\W\d_]", address):  # an email address, or the name of a company
        return address.casefold()
    return re.sub(r"\D", "", address)[-9:]


def _contact_names(backup: Backup) -> Callable[[str | None], str | None]:
    """A function that gives the name for a number or an email address, or None if no or several contacts have it."""
    names: defaultdict[str, set[str]] = defaultdict(set)
    # Messages are readable without the names, so missing or damaged contacts are no error here.
    with suppress(SupervisorError, sqlite3.Error, OSError):
        for contact in read_contacts(backup):
            name = " ".join(filter(None, (contact["first_name"], contact["last_name"]))) or contact["organization"]
            for address in (*contact["phones"], *contact["emails"]) if name else ():
                names[_address_key(str(address))].add(str(name))

    def name_of(address: str | None) -> str | None:
        found = names.get(_address_key(address), set()) if address else set[str]()
        return next(iter(found)) if len(found) == 1 else None

    return name_of


def _chat_names(database: sqlite3.Connection, name_of: Callable[[str | None], str | None]) -> dict[int, str]:
    """The name of each chat: its own, that of the contact, or those of the members."""
    members: defaultdict[int, list[str]] = defaultdict(list)
    if database.execute("SELECT 1 FROM sqlite_master WHERE name = 'chat_handle_join'").fetchone():
        query = """
            SELECT link.chat_id, handle.id FROM chat_handle_join link
            JOIN handle ON handle.ROWID = link.handle_id WHERE handle.id != '' ORDER BY link.chat_id, handle.ROWID
        """
        for chat, address in database.execute(query):
            members[chat].append(name_of(address) or address)
    names: dict[int, tuple[str, str]] = {}
    given: set[int] = set()
    for chat, identifier, own_name in database.execute("SELECT ROWID, chat_identifier, display_name FROM chat"):
        if own_name:
            given.add(chat)
        group = ", ".join(members[chat]) if len(members[chat]) > 1 else None
        if name := own_name or name_of(identifier) or group or identifier:
            names[chat] = (str(name), str(identifier))
    # Two people can have the same name. Their chats must not become one.
    uses = Counter(name for name, _ in set(names.values()))
    return {
        chat: name if chat in given or uses[name] == 1 else f"{name} ({identifier})"
        for chat, (name, identifier) in names.items()
    }


def read_messages(backup: Backup) -> Iterator[dict[str, Any]]:
    files_query = """
        SELECT link.message_id, attachment.filename FROM message_attachment_join link
        JOIN attachment ON attachment.ROWID = link.attachment_id WHERE typeof(attachment.filename) = 'text'
    """
    with backup.open_database("messages", ("HomeDomain", "Library/SMS/sms.db")) as database:
        name_of = _contact_names(backup)
        chats = _chat_names(database, name_of)
        files: dict[int, list[str]] = {}
        for message, name in database.execute(files_query):
            files.setdefault(message, []).append(f"MediaDomain/{name.removeprefix('~/')}")
        for row, text, body, date, from_me, service, sender, chat in database.execute(MESSAGES_QUERY):
            yield {
                "date": _message_time(date),
                "chat": chats.get(chat),
                "sender": "me" if from_me else name_of(sender) or sender,
                "address": None if from_me else sender,
                "service": service,
                "text": text if text is not None else _attributed_text(body),
                "files": files.get(row, []),
            }
