# ABOUTME: Tests the update of iOS up to the point where a real device would leave its normal mode.
# ABOUTME: A local web server has the list of iOS versions and the file. The simulated iPhone refuses to enter recovery.
import asyncio
import plistlib
import sys
import zipfile
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from backup_factory import create_backup
from firmware_server import CONTENT, FirmwareServer
from simulator import SimulatedIPhone

from idevice_configurator import device, ios_update
from idevice_configurator.checks import State
from idevice_configurator.errors import SupervisorError
from idevice_configurator.ios_update import Firmware

RULE = 'ACTION=="add", SUBSYSTEM=="usb", ATTR{idVendor}=="05ac", ATTR{idProduct}=="122[27]|128[0-3]", '


@pytest.fixture
def web(monkeypatch: pytest.MonkeyPatch) -> Iterator[FirmwareServer]:
    server = FirmwareServer()
    monkeypatch.setattr(ios_update, "CATALOG", server.address + "/v4/device/{}")
    monkeypatch.setattr(ios_update, "DOWNLOADS", server.address + "/")
    yield server
    server.close()


@pytest.fixture
def firmware(web: FirmwareServer) -> Firmware:
    web.offer("18.6")
    found = ios_update.find("iPhone14,5", "18.5")
    assert found is not None
    return found


def test_the_newest_signed_version_is_offered(web: FirmwareServer) -> None:
    for version, signed in (("18.6", True), ("18.10", True), ("18.9", True), ("19.0", False)):
        web.offer(version, signed=signed)
    found = ios_update.find("iPhone14,5", "18.5")
    assert found is not None
    assert (found.version, found.size) == ("18.10", len(CONTENT))
    assert ios_update.find("iPhone14,5", "18.10") is None


def test_a_file_that_is_not_from_apple_is_refused(web: FirmwareServer) -> None:
    web.offer("18.6", url="https://example.com/18.6.ipsw")
    with pytest.raises(SupervisorError, match="not a download of Apple"):
        ios_update.find("iPhone14,5", "18.5")


def test_an_answer_that_is_not_a_list_of_versions_is_an_error(web: FirmwareServer) -> None:
    del web.offer("18.6")["sha256sum"]
    with pytest.raises(SupervisorError, match="unknown format"):
        ios_update.find("iPhone14,5", "18.5")


async def test_the_file_is_downloaded_and_verified(firmware: Firmware, tmp_path: Path) -> None:
    percentages: list[int] = []
    path = await ios_update.download(firmware, tmp_path / "cache", percentages.append)
    assert path.read_bytes() == CONTENT
    assert percentages[-1] == 100
    assert percentages == sorted(set(percentages))


async def test_a_download_continues_and_a_complete_file_is_used_again(
    web: FirmwareServer, firmware: Firmware, tmp_path: Path
) -> None:
    (tmp_path / "18.6.ipsw.part").write_bytes(CONTENT[:1000])
    path = await ios_update.download(firmware, tmp_path)
    assert path.read_bytes() == CONTENT
    assert web.ranges == ["bytes=1000-"]
    assert await ios_update.download(firmware, tmp_path) == path
    assert len(web.ranges) == 1


async def test_a_damaged_file_is_deleted(web: FirmwareServer, firmware: Firmware, tmp_path: Path) -> None:
    web.content = bytes(len(CONTENT))
    with pytest.raises(SupervisorError, match="damaged"):
        await ios_update.download(firmware, tmp_path)
    assert list(tmp_path.iterdir()) == []


async def test_a_damaged_complete_file_is_not_installed(firmware: Firmware, tmp_path: Path) -> None:
    (tmp_path / "18.6.ipsw").write_bytes(b"damaged")
    with pytest.raises(SupervisorError, match="damaged"):
        await ios_update.verify(firmware, tmp_path / "18.6.ipsw")


@pytest.mark.parametrize(
    ("name", "text", "allowed"),
    [
        ("39-libirecovery.rules", RULE + 'TAG+="uaccess"', True),
        ("39-libirecovery.rules", RULE + 'MODE="0666"', True),
        ("39-libirecovery.rules", RULE + 'GROUP="no-such-group", MODE="0660"', False),
        ("39-libirecovery.rules", "# " + RULE + 'TAG+="uaccess"', False),
        ("99-late.rules", RULE + 'TAG+="uaccess"', False),  # systemd reads the tag in its rule 73
        ("39-dfu.rules", RULE.replace("|128[0-3]", "") + 'TAG+="uaccess"', False),
        ("39-usbmuxd.rules", 'SUBSYSTEM=="usb", ENV{PRODUCT}=="5ac/12[9a][0-9a-f]/*", OWNER="usbmux"', False),
    ],
)
def test_the_rule_for_recovery_mode_is_found(tmp_path: Path, name: str, text: str, allowed: bool) -> None:
    (tmp_path / name).write_text(text + "\n")
    assert ios_update.recovery_allowed([tmp_path, tmp_path / "missing"]) is (
        allowed and sys.platform == "linux"
    )  # only Linux has these rules


async def problems(directory: Path) -> list[str]:
    async with device.connect() as lockdown:
        checks = await ios_update.check(lockdown, directory)
    return [check.text for check in checks if check.state == State.FAILED]


def dated_backup(directory: Path, udid: str, age: timedelta) -> None:
    taken = (datetime.now(UTC) - age).replace(tzinfo=None)
    create_backup(directory / udid, [], "secret", info={"Device Name": "Test iPhone", "Last Backup Date": taken})


async def test_the_checks_before_an_update(
    iphone: SimulatedIPhone, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ios_update, "recovery_allowed", lambda: True)
    (text,) = await problems(tmp_path / "none")
    assert "no backup of this device" in text
    dated_backup(tmp_path / "old", iphone.udid, timedelta(days=2))
    (text,) = await problems(tmp_path / "old")
    assert "older than a day" in text
    dated_backup(tmp_path / "fresh", iphone.udid, timedelta(hours=1))
    assert await problems(tmp_path / "fresh") == []
    iphone.battery_level = 20
    (text,) = await problems(tmp_path / "fresh")
    assert "20 %" in text
    monkeypatch.setattr(ios_update, "recovery_allowed", lambda: False)
    assert any("recovery mode" in text for text in await problems(tmp_path / "fresh"))


async def test_a_device_without_a_cable_is_refused(wifi_iphone: tuple[SimulatedIPhone, str], tmp_path: Path) -> None:
    iphone, address = wifi_iphone
    async with device.connect(iphone.udid, host=address) as lockdown:
        checks = await ios_update.check(lockdown, tmp_path)
    assert any("by USB" in check.text for check in checks if check.state == State.FAILED)


def ipsw(path: Path, behavior: str, device_class: str = "d17ap") -> Path:
    identity = {
        "ApBoardID": "0x0",
        "ApChipID": "0x0",
        "Info": {"DeviceClass": device_class, "RestoreBehavior": behavior, "Variant": "Test"},
        "Manifest": {},
    }
    manifest = {"ProductVersion": "18.6", "ProductBuildVersion": "22G86", "BuildIdentities": [identity]}
    with zipfile.ZipFile(path, "w") as file:
        file.writestr("BuildManifest.plist", plistlib.dumps(manifest))
    return path


@pytest.mark.parametrize(("behavior", "device_class"), [("Erase", "d17ap"), ("Update", "n71ap")])
async def test_a_file_that_erases_or_is_for_another_device_never_starts(
    iphone: SimulatedIPhone, tmp_path: Path, behavior: str, device_class: str
) -> None:
    """The simulated iPhone fails the test if the program asks it to enter the recovery mode."""
    iphone.values["HardwareModel"] = "D17AP"
    stages: list[str] = []
    with pytest.raises(SupervisorError, match="The update failed"):
        await ios_update.install(
            iphone.udid, ipsw(tmp_path / "test.ipsw", behavior, device_class), tmp_path / "log", stages.append
        )
    assert stages == []


def fake_worker(monkeypatch: pytest.MonkeyPatch, script: str) -> None:
    monkeypatch.setattr(ios_update, "WORKER", [sys.executable, "-c", "import json, time, sys\n" + script])


async def test_the_progress_of_the_worker_is_reported(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake_worker(
        monkeypatch,
        "for line in ({'stage': 'Installing'}, {'percent': 40}): print(json.dumps(line), flush=True)",
    )
    stages: list[str] = []
    percentages: list[int] = []
    await ios_update.install("udid", tmp_path / "x", tmp_path / "log", stages.append, percentages.append)
    assert (stages, percentages) == (["Installing"], [40])


async def test_a_device_that_does_not_come_back_ends_the_wait(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(ios_update, "SECONDS_UNTIL_INSTALL", 0.5)
    fake_worker(monkeypatch, "time.sleep(60)")
    with pytest.raises(SupervisorError, match="Leave recovery mode"):
        await asyncio.wait_for(ios_update.install("udid", tmp_path / "x", tmp_path / "log"), 10)


async def test_a_running_installation_has_no_time_limit(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(ios_update, "SECONDS_UNTIL_INSTALL", 1)
    fake_worker(monkeypatch, "print(json.dumps({'installing': True}), flush=True); time.sleep(2)")
    await ios_update.install("udid", tmp_path / "x", tmp_path / "log")
