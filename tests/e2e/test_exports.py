# ABOUTME: End-to-end tests of the exports: every record type, the file formats and the attached files.
# ABOUTME: They run the installed command on a backup on disk, without a device.
import json
from pathlib import Path

import pytest
from backup_factory import BackupFile, app_files, changed, contacts_database, create_backup, sms_database, without_dates
from commands import run
from system import is_private

KINDS = {
    "whatsapp": 3,
    "notes": 2,
    "voicemail": 1,
    "voice-memos": 1,
    "safari-history": 1,
    "safari-bookmarks": 1,
    "calendar": 2,
}


@pytest.fixture
def backup(tmp_path: Path) -> Path:
    files = [
        *app_files(),
        BackupFile("HomeDomain", "Library/SMS/sms.db", sms_database()),
        BackupFile("HomeDomain", "Library/AddressBook/AddressBook.sqlitedb", contacts_database()),
    ]
    return create_backup(tmp_path / "b", files, "secret")


@pytest.mark.parametrize("kind", KINDS)
def test_every_record_type_is_exported(backup: Path, tmp_path: Path, kind: str) -> None:
    output = tmp_path / "out.jsonl"
    run(kind, "export", backup, output, stdin="secret\n")
    assert len(output.read_text(encoding="utf-8").splitlines()) == KINDS[kind]


def test_attached_files_are_copied_and_missing_ones_are_reported(backup: Path, tmp_path: Path) -> None:
    output, files = tmp_path / "messages.html", tmp_path / "files"
    result = run("messages", "export", backup, output, "--files", files, stdin="secret\n")
    copied = files / "MediaDomain/Library/SMS/Attachments/ab/1/dinner.jpg"
    assert copied.read_bytes() == b"dinner"
    assert is_private(files)
    assert "Copied 1 file" in result.stderr
    assert "Dinner?" in output.read_text(encoding="utf-8")


def test_messages_without_a_date_are_exported(tmp_path: Path) -> None:
    database = without_dates(sms_database(), "message", "date")
    backup = create_backup(tmp_path / "b", [BackupFile("HomeDomain", "Library/SMS/sms.db", database)])
    run("messages", "export", backup, tmp_path / "out.html")
    page = (tmp_path / "out.html").read_text(encoding="utf-8")
    assert "Hello" in page
    assert "None" not in page


def test_a_file_that_the_backup_lacks_is_counted(tmp_path: Path) -> None:
    backup = create_backup(tmp_path / "b", [BackupFile("HomeDomain", "Library/SMS/sms.db", sms_database())])
    result = run("messages", "export", backup, tmp_path / "m.jsonl", "--files", tmp_path / "files")
    assert "1 file is not in the backup" in result.stderr


def test_contacts_as_vcard_and_messages_as_pdf(backup: Path, tmp_path: Path) -> None:
    cards, pdf = tmp_path / "contacts.vcf", tmp_path / "messages.pdf"
    run("contacts", "export", backup, cards, stdin="secret\n")
    assert cards.read_text(encoding="utf-8").count("BEGIN:VCARD") == 2
    run("messages", "export", backup, pdf, stdin="secret\n")
    assert pdf.read_bytes().startswith(b"%PDF")
    assert is_private(pdf)


def test_an_unknown_format_is_refused_before_the_password_is_asked(backup: Path, tmp_path: Path) -> None:
    assert ".csv" in run("messages", "export", backup, tmp_path / "m.docx", code=1).stderr


def test_backups_are_listed(backup: Path) -> None:
    (row,) = json.loads(run("--json", "backup", "list", backup.parent).stdout)
    assert row == {"identifier": "b", "device_name": "Test iPhone", "encrypted": True}


def test_a_file_that_the_backup_lacks_cannot_replace_another(tmp_path: Path) -> None:
    backup = create_backup(tmp_path / "b", [BackupFile("HomeDomain", "Library/SMS/sms.db", sms_database())])
    mine = tmp_path / "files/MediaDomain/Library/SMS/Attachments/ab/1/dinner.jpg"
    mine.parent.mkdir(parents=True)
    mine.write_bytes(b"mine")
    result = run("messages", "export", backup, tmp_path / "m.jsonl", "--files", tmp_path / "files")
    assert "1 file is not in the backup" in result.stderr
    assert mine.read_bytes() == b"mine"


def test_damaged_files_are_named_and_an_export_without_any_file_fails(tmp_path: Path) -> None:
    backup = create_backup(tmp_path / "b", app_files())
    for blob in backup.glob("??/*"):
        if blob.read_bytes() == b"whatsapp photo":
            blob.unlink()
    output = tmp_path / "chat.jsonl"
    result = run("whatsapp", "export", backup, output, "--files", tmp_path / "files", code=1)
    assert "Damaged: AppDomainGroup-group.net.whatsapp.WhatsApp.shared/Message/Media" in result.stderr
    assert "None of the files" in result.stderr
    assert output.is_file()  # the records are complete


def exported(output: Path) -> list[str]:
    return [json.loads(line)["text"] for line in output.read_text(encoding="utf-8").splitlines()]


def test_one_chat_is_exported_with_only_its_files(backup: Path, tmp_path: Path) -> None:
    output, files = tmp_path / "chat.jsonl", tmp_path / "files"
    options = ("--chat", "jana nováková", "--files", files)
    result = run("messages", "export", backup, output, *options, stdin="secret\n")
    assert exported(output) == ["Hello", "Dobrý den " * 20]
    assert "Exported 2 records" in result.stderr
    assert not files.exists()


def test_an_unknown_chat_is_refused_before_a_file_is_written(backup: Path, tmp_path: Path) -> None:
    output = tmp_path / "chat.jsonl"
    result = run("whatsapp", "export", backup, output, "--chat", "Nobody", stdin="secret\n", code=1)
    assert "no chat with the name Nobody" in result.stderr
    assert not output.exists()


def test_days_limit_an_export(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TZ", "UTC")
    day = 86400 * 10**9
    database = changed(sms_database(), "UPDATE message SET date = ? * (ROWID - 1) + ?", day, day // 2)
    backup = create_backup(tmp_path / "b", [BackupFile("HomeDomain", "Library/SMS/sms.db", database)])
    for number, (options, texts) in enumerate(
        {
            ("--from", "2001-01-02"): ["Dobrý den " * 20, "Dinner?"],
            ("--to", "2001-01-01"): ["Hello"],
            ("--from", "2001-01-02", "--to", "2001-01-02"): ["Dobrý den " * 20],
        }.items()
    ):
        output = tmp_path / f"{number}.jsonl"
        run("messages", "export", backup, output, *options)
        assert exported(output) == texts


@pytest.mark.parametrize(
    ("days", "problem"),
    [(("--from", "2030-01-01"), "No records match"), (("--from", "2002-01-01", "--to", "2001-01-01"), "after")],
)
def test_days_without_records_are_reported(backup: Path, tmp_path: Path, days: tuple[str, ...], problem: str) -> None:
    output = tmp_path / "calls.jsonl"
    result = run("messages", "export", backup, output, *days, stdin="secret\n", code=1)
    assert problem in result.stderr
    assert not output.exists()


def test_records_without_days_have_no_option_for_them(backup: Path, tmp_path: Path) -> None:
    assert "--from" in run("contacts", "export", backup, tmp_path / "c.csv", "--from", "2001-01-01", code=2).stderr
