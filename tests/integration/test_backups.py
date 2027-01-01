# ABOUTME: Integration tests: the backups module against the simulated device's backup service.
# ABOUTME: They cover progress reports, and that a wrong password never reaches the device.
from pathlib import Path

import pytest
from backup_factory import create_backup
from simulator import SimulatedIPhone
from system import LINK_TO_ITSELF

from idevice_configurator import backups, device
from idevice_configurator.errors import SupervisorError


async def test_backup_reports_whole_percentages(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    create_backup(iphone.backup_source, [])
    reported: list[int] = []
    async with device.connect() as lockdown:
        directory = await backups.create(lockdown, tmp_path / "backups", progress=reported.append)
    assert directory == tmp_path / "backups" / iphone.udid
    assert reported == [42]


async def test_restore_reports_progress(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    create_backup(tmp_path / "backups" / iphone.udid, [])
    reported: list[int] = []
    async with device.connect() as lockdown:
        await backups.restore(lockdown, tmp_path / "backups", iphone.udid, "", progress=reported.append)
    assert reported == [50]
    assert iphone.restore_options is not None


async def test_wrong_password_never_reaches_the_device(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    create_backup(tmp_path / "backups" / iphone.udid, [], "secret")
    async with device.connect() as lockdown:
        with pytest.raises(SupervisorError, match="does not unlock"):
            await backups.restore(lockdown, tmp_path / "backups", iphone.udid, "wrong")
    assert iphone.restore_options is None


def test_find_lists_complete_backups_and_skips_everything_else(tmp_path: Path) -> None:
    create_backup(tmp_path / "plain", [])
    create_backup(tmp_path / "locked", [], "secret")
    create_backup(tmp_path / "interrupted", []).joinpath("Manifest.plist").write_bytes(b"")
    (tmp_path / "other").mkdir()
    (tmp_path / "file").touch()
    found = backups.find(tmp_path)
    assert [(item.identifier, item.encrypted) for item in found] == [("locked", True), ("plain", False)]
    assert found[0].device_name == "Test iPhone"
    assert backups.find(tmp_path / "missing") == []


def test_a_failed_copy_leaves_nothing_behind(tmp_path: Path) -> None:
    backup = create_backup(tmp_path / "phone", [])
    (backup / "broken").symlink_to("broken")  # a link to itself cannot be read
    with pytest.raises(OSError, match=LINK_TO_ITSELF):
        backups.keep_version(backup, 2)
    assert [path.name for path in tmp_path.iterdir()] == ["phone"]


async def test_the_encryption_is_read_without_the_backup_service(iphone: SimulatedIPhone) -> None:
    """iOS delays a service that starts often, by about 10 seconds."""
    del iphone.services["com.apple.mobilebackup2"]
    for encrypted in (False, True):
        iphone.will_encrypt = encrypted
        async with device.connect() as lockdown:
            assert await backups.will_encrypt(lockdown) is encrypted
