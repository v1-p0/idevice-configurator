# ABOUTME: End-to-end tests of the restore of one app from a backup.
# ABOUTME: They check that the device gets only the data of that app, and is told to keep everything else.
import sqlite3
from pathlib import Path

import pytest
from backup_factory import BackupFile, create_backup
from commands import run
from simulator import SimulatedIPhone

FILES = [
    BackupFile("AppDomain-com.example.notes", "Documents/a.txt", b"app"),
    BackupFile("AppDomainGroup-group.example", "g", b"group"),
    BackupFile("HomeDomain", "Library/SMS/sms.db", b"messages"),
]


def test_only_the_data_of_the_app_is_restored(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    iphone.apps["com.example.notes"]["GroupContainers"] = {"group.example": "/private/var/x"}
    create_backup(tmp_path / "backups/old-phone", FILES)
    arguments = ("backup", "restore-app", tmp_path / "backups", "com.example.notes", "--source", "old-phone")
    assert "--confirm" in run(*arguments, "--confirm", "wrong", code=1).stderr
    assert iphone.restore_options is None
    run(*arguments, "--confirm", iphone.udid)

    assert iphone.restore_options is not None
    assert iphone.restore_options["RemoveItemsNotRestored"] is False
    assert iphone.restore_options["RestoreSystemFiles"] is False
    assert iphone.restore_options["RestorePreserveSettings"] is True
    database = sqlite3.connect(":memory:")
    database.deserialize(iphone.restored_database)
    assert {domain for (domain,) in database.execute("SELECT domain FROM Files")} == {FILES[0].domain, FILES[1].domain}
    database.close()
    # A request to install apps again would make the device download the app from the App Store.
    assert not list(iphone.media.rglob("RestoreApplications.plist"))
    assert [path.name for path in (tmp_path / "backups").iterdir()] == ["old-phone"]


@pytest.mark.parametrize(("app", "message"), [("com.example.gone", "Install"), ("com.apple.Preferences", "no data")])
def test_an_app_that_cannot_be_restored_is_reported(
    iphone: SimulatedIPhone, tmp_path: Path, app: str, message: str
) -> None:
    create_backup(tmp_path / "backups" / iphone.udid, FILES)
    result = run("backup", "restore-app", tmp_path / "backups", app, "--confirm", iphone.udid, code=1)
    assert message in result.stderr
    assert iphone.restore_options is None
