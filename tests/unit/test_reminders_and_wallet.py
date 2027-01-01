# ABOUTME: Unit tests for the records of Reminders and Wallet in a backup.
# ABOUTME: Each account has its own Reminders store, and each pass is a folder of files.
from pathlib import Path

import pytest
from backup_factory import PASS_FOLDER, BackupFile, create_backup, reminder_and_wallet_files

from idevice_configurator.backup_reader import Backup
from idevice_configurator.errors import MissingDataError
from idevice_configurator.exports import READERS


def test_reminders_of_all_accounts_without_the_deleted_ones(tmp_path: Path) -> None:
    with Backup.open(create_backup(tmp_path / "b", reminder_and_wallet_files()), "") as backup:
        first, second = READERS["reminders"](backup)
    assert first == {
        "created": "2001-01-01T00:00:00+00:00",
        "due": "2001-01-01T00:01:00+00:00",
        "completed": None,
        "title": "Buy milk",
        "notes": "Two litres",
        "done": False,
        "flagged": True,
    }
    assert (second["done"], second["completed"]) == (True, "2001-01-01T00:02:00+00:00")


def test_wallet_passes_name_all_their_files_and_a_damaged_pass_is_kept(tmp_path: Path) -> None:
    with Backup.open(create_backup(tmp_path / "b", reminder_and_wallet_files()), "") as backup:
        boarding, broken = READERS["wallet"](backup)
    assert boarding == {
        "organization": "Air",
        "description": "Boarding pass",
        "serial_number": "42",
        "date": "2026-01-02T10:00+01:00",
        "files": [f"HomeDomain/{PASS_FOLDER}/logo.png", f"HomeDomain/{PASS_FOLDER}/pass.json"],
    }
    assert broken["description"] is None
    assert len(broken["files"]) == 1


@pytest.mark.parametrize("kind", ["reminders", "wallet"])
def test_a_backup_without_the_data_is_reported(tmp_path: Path, kind: str) -> None:
    old = BackupFile("HomeDomain", "Library/Other/Stores/x.sqlite", b"")
    with Backup.open(create_backup(tmp_path / "b", [old]), "") as backup, pytest.raises(MissingDataError):
        list(READERS[kind](backup))
