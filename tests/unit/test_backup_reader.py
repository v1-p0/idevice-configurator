# ABOUTME: Unit tests for reading backups offline: decryption, message text, and hostile file paths.
# ABOUTME: Backups are untrusted input, because an app on the phone chooses its own file names.
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from backup_factory import (
    BackupFile,
    calls_database,
    changed,
    contacts_database,
    create_backup,
    sms_database,
    without_dates,
)

from idevice_configurator import formats, vcard
from idevice_configurator.backup_reader import Backup, contact_photos, read_calls, read_contacts, read_messages
from idevice_configurator.errors import SupervisorError

SMS = BackupFile("HomeDomain", "Library/SMS/sms.db", sms_database())


def messages_with(tmp_path: Path, contacts: bytes, messages: bytes) -> list[dict[str, Any]]:
    files = [
        BackupFile("HomeDomain", "Library/AddressBook/AddressBook.sqlitedb", contacts),
        BackupFile("HomeDomain", "Library/SMS/sms.db", messages),
    ]
    with Backup.open(create_backup(tmp_path / "b", files), "") as backup:
        return list(read_messages(backup))


@pytest.mark.parametrize("password", ["", "secret"])
def test_messages_are_read_from_plain_and_encrypted_backups(tmp_path: Path, password: str) -> None:
    with Backup.open(create_backup(tmp_path / "b", [SMS], password), password) as backup:
        messages = list(read_messages(backup))
    assert [message["text"] for message in messages] == ["Hello", "Dobrý den " * 20, "Dinner?"]
    assert messages[0]["date"] == "2001-01-01T00:00:00+00:00"
    assert messages[0]["sender"] == "+420111222333"
    assert messages[1]["sender"] == "me"
    assert messages[2]["chat"] == "Family"


def test_messages_have_the_names_of_the_contacts(tmp_path: Path) -> None:
    # People write the same number in many ways.
    contacts = changed(contacts_database(), "UPDATE ABMultiValue SET value = '111 222-333' WHERE UID = 1")
    first, second, third = messages_with(tmp_path, contacts, sms_database())
    assert (first["chat"], first["sender"], first["address"]) == ("Jana Nováková", "Jana Nováková", "+420111222333")
    assert (second["chat"], second["sender"], second["address"]) == ("Jana Nováková", "me", None)
    assert third["chat"] == "Family"


def test_a_number_that_belongs_to_two_people_stays_a_number(tmp_path: Path) -> None:
    contacts = changed(contacts_database(), "INSERT INTO ABMultiValue VALUES (9, 2, 3, '+420111222333')")
    assert messages_with(tmp_path, contacts, sms_database())[0]["sender"] == "+420111222333"


def test_two_people_with_the_same_name_have_two_chats(tmp_path: Path) -> None:
    contacts = changed(contacts_database(), "INSERT INTO ABPerson VALUES (3, 'Jana', 'Nováková', NULL)")
    contacts = changed(contacts, "INSERT INTO ABMultiValue VALUES (9, 3, 3, '+420777888999')")
    messages = changed(
        sms_database(), "UPDATE chat SET chat_identifier = '+420777888999', display_name = '' WHERE ROWID = 2"
    )
    chats = [message["chat"] for message in messages_with(tmp_path, contacts, messages)]
    assert chats == ["Jana Nováková (+420111222333)"] * 2 + ["Jana Nováková (+420777888999)"]


def test_a_group_without_a_name_has_the_names_of_its_members(tmp_path: Path) -> None:
    messages = sms_database()
    for statement in (
        "UPDATE chat SET display_name = NULL WHERE ROWID = 2",
        "INSERT INTO handle VALUES (2, 'petr@example.com')",
        "CREATE TABLE chat_handle_join (chat_id INTEGER, handle_id INTEGER)",
        "INSERT INTO chat_handle_join VALUES (1, 1), (2, 1), (2, 2)",
    ):
        messages = changed(messages, statement)
    assert messages_with(tmp_path, contacts_database(), messages)[2]["chat"] == "Jana Nováková, petr@example.com"


def test_messages_are_read_when_the_contacts_are_damaged(tmp_path: Path) -> None:
    assert messages_with(tmp_path, b"damaged" * 1000, sms_database())[0]["sender"] == "+420111222333"


def test_wrong_and_missing_passwords_are_reported(tmp_path: Path) -> None:
    directory = create_backup(tmp_path / "b", [SMS], "secret")
    with pytest.raises(SupervisorError, match="does not unlock"), Backup.open(directory, "wrong"):
        pass
    with pytest.raises(SupervisorError, match="encrypted"), Backup.open(directory, ""):
        pass


def test_directory_that_is_not_a_backup_is_reported(tmp_path: Path) -> None:
    with pytest.raises(SupervisorError, match="not an iOS backup"), Backup.open(tmp_path, ""):
        pass


def test_extract_writes_the_files_of_the_domain(tmp_path: Path) -> None:
    files = [BackupFile("CameraRollDomain", "Media/a.jpg", b"jpg"), SMS]
    with Backup.open(create_backup(tmp_path / "b", files, "secret"), "secret") as backup:
        assert backup.extract(tmp_path / "out", "CameraRollDomain") == 1
    assert (tmp_path / "out/CameraRollDomain/Media/a.jpg").read_bytes() == b"jpg"
    assert not (tmp_path / "out/HomeDomain").exists()


@pytest.mark.parametrize(("domain", "path"), [("HomeDomain", "../../evil"), ("..", "evil"), ("HomeDomain", "/evil")])
def test_extract_refuses_paths_outside_the_destination(tmp_path: Path, domain: str, path: str) -> None:
    directory = create_backup(tmp_path / "b", [BackupFile(domain, path, b"x")])
    with Backup.open(directory, "") as backup, pytest.raises(SupervisorError, match="outside"):
        backup.extract(tmp_path / "out", None)
    assert not list(tmp_path.rglob("evil"))


def test_contacts_have_their_numbers_and_addresses(tmp_path: Path) -> None:
    file = BackupFile("HomeDomain", "Library/AddressBook/AddressBook.sqlitedb", contacts_database())
    with Backup.open(create_backup(tmp_path / "b", [file]), "") as backup:
        person, company = read_contacts(backup)
    assert person == {
        "first_name": "Jana",
        "middle_name": None,
        "last_name": "Nováková",
        "nickname": None,
        "organization": None,
        "department": None,
        "job_title": None,
        "phones": ["+420111222333", "+420444555666"],
        "emails": ["jana@example.com"],
        "addresses": [],
        "birthday": None,
        "notes": None,
    }
    assert company["organization"] == "Example Ltd"
    assert company["phones"] == []


def full_contact() -> bytes:
    """The first contact with everything that a card shows, in the tables of a real iPhone."""
    database = contacts_database()
    for column in ("Middle", "Nickname", "Department", "JobTitle", "Note", "Birthday"):
        database = changed(database, f"ALTER TABLE ABPerson ADD COLUMN {column} TEXT")
    for statement in (
        "UPDATE ABPerson SET Middle = 'Eva', Nickname = 'Janička', JobTitle = 'Engineer', Note = 'Likes; tea',"
        " Organization = 'Example Ltd', Department = 'Research', Birthday = '-347112000.0' WHERE ROWID = 1",
        "CREATE TABLE ABMultiValueEntryKey (value TEXT)",
        "INSERT INTO ABMultiValueEntryKey (rowid, value) VALUES (1, 'Street'), (2, 'City'), (3, 'ZIP'),"
        " (4, 'CountryCode'), (5, 'Country')",
        "CREATE TABLE ABMultiValueEntry (parent_id INTEGER, key INTEGER, value TEXT)",
        "INSERT INTO ABMultiValueEntry VALUES (4, 1, 'Dlouhá 1'), (4, 2, 'Praha'), (4, 3, '110 00'), (4, 4, 'cz'),"
        " (4, 5, 'Czechia')",
    ):
        database = changed(database, statement)
    return database


def test_contacts_have_the_details_of_a_card(tmp_path: Path) -> None:
    file = BackupFile("HomeDomain", "Library/AddressBook/AddressBook.sqlitedb", full_contact())
    with Backup.open(create_backup(tmp_path / "b", [file]), "") as backup:
        person, company = read_contacts(backup)
    assert person["birthday"] == "1990-01-01"
    assert person["job_title"] == "Engineer"
    assert person["addresses"] == [
        {"street": "Dlouhá 1", "postal_code": "110 00", "city": "Praha", "state": None, "country": "Czechia"}
    ]
    assert (company["birthday"], company["addresses"]) == (None, [])
    (card, _) = vcard.parse(formats.render("contacts", [person, company], ".vcf"))
    assert card.birthday == date(1990, 1, 1)
    assert card.fields["notes"] == "Likes; tea"
    assert (card.fields["middle name"], card.fields["nickname"]) == ("Eva", "Janička")
    assert (card.fields["department"], card.fields["job title"]) == ("Research", "Engineer")
    parts = {"street": "Dlouhá 1", "city": "Praha", "postal code": "110 00", "country": "Czechia"}
    assert card.addresses == [("other", parts)]
    assert "Dlouhá 1, 110 00, Praha, Czechia" in formats.render("contacts", [person], ".csv").decode()


def test_the_largest_picture_of_a_contact_is_read(tmp_path: Path) -> None:
    pictures = changed(contacts_database(), "CREATE TABLE ABThumbnailImage (record_id, format, data BLOB)")
    pictures = changed(pictures, "INSERT INTO ABThumbnailImage VALUES (1, 0, ?), (1, 5, ?), (2, 0, NULL)", b"a", b"abc")
    file = BackupFile("HomeDomain", "Library/AddressBook/AddressBookImages.sqlitedb", pictures)
    with Backup.open(create_backup(tmp_path / "b", [file]), "") as backup:
        assert contact_photos(backup) == {1: b"abc"}
    with Backup.open(create_backup(tmp_path / "empty", [SMS]), "") as backup:
        assert contact_photos(backup) == {}


def test_calls_have_a_direction_and_missed_calls_are_marked(tmp_path: Path) -> None:
    file = BackupFile("HomeDomain", "Library/CallHistoryDB/CallHistory.storedata", calls_database())
    with Backup.open(create_backup(tmp_path / "b", [file]), "") as backup:
        answered, outgoing, missed = read_calls(backup)
    assert answered == {
        "date": "2001-01-01T00:00:00+00:00",
        "address": "+420111222333",
        "direction": "incoming",
        "answered": True,
        "duration_seconds": 61.5,
    }
    assert (outgoing["address"], outgoing["direction"]) == ("+420444555666", "outgoing")
    assert (missed["address"], missed["answered"]) == (None, False)


def test_messages_and_calls_without_a_date_are_read(tmp_path: Path) -> None:
    files = [
        BackupFile("HomeDomain", "Library/SMS/sms.db", without_dates(sms_database(), "message", "date")),
        BackupFile(
            "HomeDomain",
            "Library/CallHistoryDB/CallHistory.storedata",
            without_dates(calls_database(), "ZCALLRECORD", "ZDATE"),
        ),
    ]
    with Backup.open(create_backup(tmp_path / "b", files), "") as backup:
        messages, calls = list(read_messages(backup)), list(read_calls(backup))
    assert (messages[0]["text"], messages[0]["date"]) == ("Hello", None)
    assert messages[2]["date"] == "2001-01-01T00:02:00+00:00"
    assert [call["date"] for call in calls] == [None, "2001-01-01T00:01:00+00:00", "2001-01-01T00:02:00+00:00"]
