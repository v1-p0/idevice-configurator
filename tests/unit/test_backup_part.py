# ABOUTME: Unit tests for the reduced copy of a backup that holds the data of one app only.
# ABOUTME: The copy must open like a normal backup, plain and encrypted, and must not change the original.
from pathlib import Path

import pytest
from backup_factory import BackupFile, create_backup

from idevice_configurator.backup_reader import Backup, app_domains
from idevice_configurator.errors import MissingDataError

FILES = [
    BackupFile("AppDomain-com.example.notes", "Documents/a.txt", b"app"),
    BackupFile("AppDomainPlugin-com.example.notes.widget", "w", b"widget"),
    BackupFile("AppDomainGroup-group.example", "g", b"group"),
    BackupFile("AppDomain-com.example.notes2", "x", b"another app"),
    BackupFile("AppDomainGroup-group.other", "x", b"another group"),
    BackupFile("HomeDomain", "Library/SMS/sms.db", b"messages"),
]


@pytest.mark.parametrize("password", ["", "secret"])
def test_the_copy_holds_only_the_data_of_the_app(tmp_path: Path, password: str) -> None:
    source = create_backup(tmp_path / "source", FILES, password)
    before = {path: path.read_bytes() for path in source.rglob("*") if path.is_file()}
    with Backup.open(source, password) as backup:
        backup.write_part(tmp_path / "part", app_domains(backup, "com.example.notes", ["group.example"]))
    with Backup.open(tmp_path / "part", password) as part:
        contents = {domain: part.read_file(domain, path) for domain, path in part.list_files(None)}
    assert contents == {file.domain: file.data for file in FILES[:3]}
    assert len([path for path in (tmp_path / "part").glob("??/*")]) == 3
    assert {path: path.read_bytes() for path in source.rglob("*") if path.is_file()} == before


def test_an_app_without_data_is_reported(tmp_path: Path) -> None:
    source = create_backup(tmp_path / "source", FILES)
    with Backup.open(source, "") as backup, pytest.raises(MissingDataError):
        app_domains(backup, "com.example.missing", [])
