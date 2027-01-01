# ABOUTME: Tests the checks before a move to a new device, against a simulated iPhone and a backup on disk.
# ABOUTME: A value that the device does not give must be a warning, never a pass.
import plistlib
from pathlib import Path

import pytest
from backup_factory import create_backup
from simulator import SimulatedIPhone

from idevice_configurator import device, move
from idevice_configurator.checks import Check, State

OLD = "00008110-000000000000AAAA"


@pytest.fixture
def backup(home: Path) -> Path:
    return create_backup(home / "backups" / OLD, [], "secret")


async def failures(backup: Path, state: State = State.FAILED) -> list[str]:
    async with device.connect() as lockdown:
        checks: list[Check] = await move.check(lockdown, backup)
    return [check.text for check in checks if check.state == state]


async def test_a_ready_device_passes_all_checks(iphone: SimulatedIPhone, backup: Path) -> None:
    del iphone
    assert await failures(backup) == []
    assert await failures(backup, State.WARNING) == []


async def test_the_old_device_cannot_be_the_new_one(iphone: SimulatedIPhone, home: Path) -> None:
    (text,) = await failures(create_backup(home / "backups" / f"{iphone.udid} 2026-12-01 120000", [], "secret"))
    assert "This is the old device" in text


async def test_a_device_that_is_not_activated_is_refused(iphone: SimulatedIPhone, backup: Path) -> None:
    iphone.activation_state = "Unactivated"
    (text,) = await failures(backup)
    assert "not activated" in text


@pytest.mark.parametrize(("version", "refused"), [("18.4.1", True), ("18.5", False), ("18.10", False)])
async def test_an_older_ios_is_refused(iphone: SimulatedIPhone, backup: Path, version: str, refused: bool) -> None:
    iphone.values["ProductVersion"] = version
    texts = await failures(backup)
    assert [("Update the device first" in text) for text in texts] == [True] * refused


async def test_find_my_must_be_off(iphone: SimulatedIPhone, backup: Path) -> None:
    iphone.find_my = True
    (text,) = await failures(backup)
    assert "Find My is on" in text
    iphone.find_my = None
    assert await failures(backup) == []
    (text,) = await failures(backup, State.WARNING)
    assert "does not say if Find My is on" in text


async def test_the_backup_must_fit(iphone: SimulatedIPhone, backup: Path) -> None:
    (backup / "large").write_bytes(bytes(100_000))
    iphone.storage["AmountDataAvailable"] = 50_000
    assert await failures(backup) == []
    (text,) = await failures(backup, State.WARNING)
    assert "more than the free space" in text
    iphone.storage["TotalDataCapacity"] = 60_000
    (text,) = await failures(backup)
    assert "larger than the device" in text


@pytest.mark.usefixtures("iphone")
async def test_an_incomplete_or_unencrypted_backup_is_reported(home: Path, backup: Path) -> None:
    (backup / "Status.plist").write_bytes(plistlib.dumps({"SnapshotState": "uploading"}))
    (text,) = await failures(backup)
    assert "not complete" in text
    (backup / "Status.plist").unlink()
    assert await failures(backup) == []
    (text,) = await failures(backup, State.WARNING)
    assert "does not say if it is complete" in text
    plain = create_backup(home / "backups/plain", [])
    (text,) = await failures(plain, State.WARNING)
    assert "not encrypted" in text


@pytest.mark.usefixtures("iphone")
async def test_a_backup_without_its_ios_version_is_a_warning(backup: Path) -> None:
    (backup / "Info.plist").write_bytes(plistlib.dumps({"Device Name": "Old"}))
    (text,) = await failures(backup, State.WARNING)
    assert "does not say its iOS version" in text
