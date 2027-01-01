# ABOUTME: Unit tests with damaged or unusual data in a backup. One wrong value must not hide all the other records.
# ABOUTME: A file that cannot be used at all gives an error that the user interfaces show, not a crash.
import plistlib
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from backup_factory import (
    BackupFile,
    app_files,
    calls_database,
    changed,
    contacts_database,
    create_backup,
    sms_database,
)
from full_disk import full_disk

from idevice_configurator import backups, blueprints, records
from idevice_configurator.backup_reader import Backup, is_encrypted, read_calls, read_contacts, read_messages
from idevice_configurator.editor import Profile
from idevice_configurator.errors import SupervisorError
from idevice_configurator.formats import render
from idevice_configurator.gui import viewer

SMS = "Library/SMS/sms.db"
Reader = Callable[[Backup], Iterator[dict[str, Any]]]


def read(tmp_path: Path, reader: Reader, path: str, data: bytes) -> list[dict[str, Any]]:
    with Backup.open(create_backup(tmp_path / "b", [BackupFile("HomeDomain", path, data)]), "") as backup:
        return list(reader(backup))


def app_database(name: str) -> tuple[str, bytes]:
    return next((file.path, file.data) for file in app_files() if file.path.endswith(name))


def test_messages_of_ios_10_have_their_dates_in_seconds(tmp_path: Path) -> None:
    database = changed(sms_database(), "UPDATE message SET date = 500000000")
    assert {item["date"] for item in read(tmp_path, read_messages, SMS, database)} == {"2016-11-05T00:53:20+00:00"}


def test_a_date_outside_of_the_calendar_is_no_date(tmp_path: Path) -> None:
    database = changed(calls_database(), "UPDATE ZCALLRECORD SET ZDATE = 1e300 WHERE Z_PK = 1")
    calls = read(tmp_path, read_calls, "Library/CallHistoryDB/CallHistory.storedata", database)
    assert sorted(str(call["date"]) for call in calls)[-1] == "None"
    assert len(calls) == 3


@pytest.mark.parametrize("body", [b"NSString\1\1\1\1\1\x81", b"NSString\1\1\1\1\1\x82\1"])
def test_a_message_with_a_cut_text_does_not_hide_the_others(tmp_path: Path, body: bytes) -> None:
    database = changed(sms_database(), "UPDATE message SET text = NULL, attributedBody = ? WHERE ROWID = 1", body)
    assert [item["text"] for item in read(tmp_path, read_messages, SMS, database)][::2] == [None, "Dinner?"]


def test_text_that_is_not_utf_8_is_read(tmp_path: Path) -> None:
    database = changed(sms_database(), "UPDATE message SET text = CAST(? AS TEXT) WHERE ROWID = 1", b"Hi \xf0\x9f")
    assert read(tmp_path, read_messages, SMS, database)[0]["text"] == "Hi \ufffd"


def test_a_voicemail_without_a_date_is_read(tmp_path: Path) -> None:
    path, database = app_database("voicemail.db")
    found = read(tmp_path, records.read_voicemail, path, changed(database, "UPDATE voicemail SET date = NULL"))
    assert [item["date"] for item in found] == [None]


def test_an_event_without_a_start_does_not_stop_the_calendar_file(tmp_path: Path) -> None:
    path, database = app_database("Calendar.sqlitedb")
    statement = "UPDATE CalendarItem SET start_date = NULL, end_date = NULL WHERE ROWID = 1"
    found = read(tmp_path, records.read_calendar, path, changed(database, statement))
    assert len(found) == 2
    assert render("calendar", found, ".ics").count(b"BEGIN:VEVENT") == 1


def test_an_empty_number_of_a_contact_is_left_out(tmp_path: Path) -> None:
    database = changed(contacts_database(), "UPDATE ABMultiValue SET value = NULL WHERE UID = 1")
    person, _ = read(tmp_path, read_contacts, "Library/AddressBook/AddressBook.sqlitedb", database)
    assert person["phones"] == ["+420444555666"]


def test_bytes_in_a_text_column_are_exported(tmp_path: Path) -> None:
    database = changed(sms_database(), "UPDATE message SET service = x'00ff' WHERE ROWID = 1")
    assert render("messages", read(tmp_path, read_messages, SMS, database), ".jsonl").count(b"\n") == 3


@pytest.mark.parametrize("content", [b"garbage", b"<plist version='1.0'><array/></plist>", b"<plist><dict>"])
def test_a_damaged_manifest_is_reported(tmp_path: Path, content: bytes) -> None:
    backup = create_backup(tmp_path / "b", [])
    (backup / "Manifest.plist").write_bytes(content)
    with pytest.raises(SupervisorError, match="damaged"):
        is_encrypted(backup)


def test_a_cut_file_in_an_encrypted_backup_is_reported(tmp_path: Path) -> None:
    directory = create_backup(tmp_path / "b", [BackupFile("HomeDomain", SMS, sms_database())], "secret")
    (file,) = directory.glob("??/*")
    file.write_bytes(file.read_bytes()[:-16])
    with Backup.open(directory, "secret") as backup, pytest.raises(SupervisorError, match="damaged"):
        list(read_messages(backup))


def test_only_complete_backups_are_found(tmp_path: Path) -> None:
    for name in ("phone", "phone 2026-01-01 000000.partial", "odd"):
        create_backup(tmp_path / name, [])
    (tmp_path / "odd/Info.plist").write_bytes(b"<plist version='1.0'><array/></plist>")
    assert [item.identifier for item in backups.find(tmp_path)] == ["phone"]


def encrypted(tmp_path: Path) -> Path:
    return create_backup(tmp_path / "b", [BackupFile("HomeDomain", SMS, sms_database())], "secret")


def edit_manifest(backup: Path, change: Callable[[dict[str, Any]], object]) -> None:
    content = plistlib.loads((backup / "Manifest.plist").read_bytes())
    change(content)
    (backup / "Manifest.plist").write_bytes(plistlib.dumps(content))


KEY_DAMAGE: list[Callable[[dict[str, Any]], object]] = [
    lambda content: content.pop("BackupKeyBag"),
    lambda content: content.pop("ManifestKey"),
    lambda content: content.update(ManifestKey=b"\x63\0\0\0" + content["ManifestKey"][4:]),
    lambda content: content.update(ManifestKey=content["ManifestKey"][:4] + bytes(40)),
    lambda content: content.update(ManifestKey=b"x"),
    lambda content: content.update(BackupKeyBag=content["BackupKeyBag"][:30]),
]


@pytest.mark.parametrize("change", KEY_DAMAGE)
def test_damaged_keys_of_an_encrypted_backup_are_reported(
    tmp_path: Path, change: Callable[[dict[str, Any]], object]
) -> None:
    backup = encrypted(tmp_path)
    edit_manifest(backup, change)
    with pytest.raises(SupervisorError, match="damaged"), Backup.open(backup, "secret"):
        pass


def test_a_cut_list_of_files_is_reported(tmp_path: Path) -> None:
    backup = encrypted(tmp_path)
    file = backup / "Manifest.db"
    file.write_bytes(file.read_bytes()[:-5])
    with pytest.raises(SupervisorError, match="damaged"), Backup.open(backup, "secret"):
        pass


def test_empty_databases_are_reported(tmp_path: Path) -> None:
    with pytest.raises(SupervisorError, match="empty"):
        read(tmp_path, read_messages, SMS, b"")
    (tmp_path / "b/Manifest.db").write_bytes(b"")
    with pytest.raises(SupervisorError, match="empty"), Backup.open(tmp_path / "b", ""):
        pass


def nested_plist() -> bytes:
    """A binary property list with thousands of lists in each other."""
    depth = 5000
    objects = [b"\xa1" + (number + 1).to_bytes(2) for number in range(depth)] + [b"\x50"]
    offsets = [8]
    for item in objects:
        offsets.append(offsets[-1] + len(item))
    table = b"".join(offset.to_bytes(4) for offset in offsets[:-1])
    trailer = bytes(6) + b"\x04\x02" + len(objects).to_bytes(8) + bytes(8) + offsets[-1].to_bytes(8)
    return b"bplist00" + b"".join(objects) + table + trailer


@pytest.mark.parametrize("content", [nested_plist(), b'<?xml version="1.0" encoding="nope"?><plist><dict/></plist>'])
def test_an_unusual_property_list_does_not_hide_the_other_backups(tmp_path: Path, content: bytes) -> None:
    create_backup(tmp_path / "good", [])
    (create_backup(tmp_path / "odd", []) / "Info.plist").write_bytes(content)
    assert [item.identifier for item in backups.find(tmp_path)] == ["good"]
    with pytest.raises(SupervisorError):
        Profile.load(content)


@pytest.mark.parametrize("details", [b"[" * 200_000, rb'{"description": "\ud800"}'])
def test_an_unusual_pass_does_not_stop_the_export(tmp_path: Path, details: bytes) -> None:
    found = read(tmp_path, records.read_wallet, "Library/Passes/Cards/x.pkpass/pass.json", details)
    for suffix in (".jsonl", ".csv", ".html"):
        assert render("wallet", found, suffix)


def test_an_event_on_the_last_day_of_the_calendar_is_exported() -> None:
    event = {"start": "9999-12-31T00:00:00+00:00", "end": None, "all_day": True, "title": "x"}
    content = render("calendar", [event | {"location": None, "notes": None}], ".ics")
    assert b"DTSTART;VALUE=DATE:99991231" in content


@pytest.mark.parametrize("value", [5, "text", b"\xff\x00", 1e300, float("inf"), None])
@pytest.mark.parametrize(
    ("reader", "path", "column"),
    [
        (read_messages, SMS, "message.attributedBody"),
        (read_messages, SMS, "attachment.filename"),
        (read_calls, "Library/CallHistoryDB/CallHistory.storedata", "ZCALLRECORD.ZDURATION"),
        (read_contacts, "Library/AddressBook/AddressBook.sqlitedb", "ABPerson.First"),
        (records.read_whatsapp, "ChatStorage.sqlite", "ZWAMESSAGE.ZFROMJID"),
        (records.read_notes, "NoteStore.sqlite", "ZICNOTEDATA.ZDATA"),
    ],
)
def test_a_value_of_a_wrong_type_does_not_hide_the_records(
    tmp_path: Path, reader: Reader, path: str, column: str, value: object
) -> None:
    databases = {
        SMS: sms_database,
        "Library/CallHistoryDB/CallHistory.storedata": calls_database,
        "Library/AddressBook/AddressBook.sqlitedb": contacts_database,
    }
    domain = "HomeDomain"
    if path in databases:
        data = databases[path]()
    else:
        domain, data = next((file.domain, file.data) for file in app_files() if file.path == path)
    table, _, name = column.partition(".")
    data = changed(data, f"UPDATE {table} SET {name} = ?", value)  # noqa: S608 - the names are the ones above
    with Backup.open(create_backup(tmp_path / "b", [BackupFile(domain, path, data)]), "") as backup:
        found = list(reader(backup))
    assert len(found) > 1
    assert all(viewer.row(record)["title"] for record in found)


def test_a_password_that_is_not_utf_8_is_a_wrong_password(tmp_path: Path) -> None:
    directory = create_backup(tmp_path / "b", [], "secret")
    with pytest.raises(SupervisorError, match="does not unlock"), Backup.open(directory, "s\udce8cret"):
        pass


@pytest.mark.usefixtures("home")
def test_the_name_of_a_profile_fits_in_a_file_system() -> None:
    blueprints.create("class")
    path = blueprints.new_profile_path("class", "\U00020000" * 80)
    path.write_bytes(b"")
    assert blueprints.new_profile_path("class", "\U00020000" * 80) != path


@pytest.mark.parametrize("name", ["/{folder}/private", "../private"])
def test_a_backup_cannot_name_a_file_outside_of_it(tmp_path: Path, name: str) -> None:
    (tmp_path / "private").write_bytes(b"private")
    directory = create_backup(tmp_path / "b", [BackupFile("HomeDomain", "a.txt", b"x")])
    with closing(sqlite3.connect(directory / "Manifest.db")) as manifest:
        manifest.execute("UPDATE Files SET fileID = ?", (name.format(folder=str(tmp_path).strip("/")),))
        manifest.commit()
    with Backup.open(directory, "") as backup:
        with pytest.raises(SupervisorError, match="damaged"):
            backup.read_file("HomeDomain", "a.txt")
        with pytest.raises(SupervisorError, match="damaged"):
            backup.write_part(tmp_path / "part", ["HomeDomain"])


@pytest.mark.usefixtures("home")
def test_a_full_disk_keeps_the_earlier_layout_of_a_blueprint() -> None:
    blueprints.create("class")
    blueprints.add_home_screen("class", plistlib.dumps([["first"]]))
    path = blueprints.find("class", "home-screen.plist").path
    before = path.read_bytes()
    source = path.with_name("other.plist")
    source.write_bytes(plistlib.dumps([["second"]]))
    with full_disk(), pytest.raises(OSError, match="too large"):
        blueprints.add("class", source)
    assert path.read_bytes() == before
