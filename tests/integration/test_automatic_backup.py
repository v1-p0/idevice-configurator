# ABOUTME: Tests the backup that the timer starts: how it finds the device, asks for the passcode and saves its result.
# ABOUTME: A stand-in for notify-send records the notifications. The device is the simulated iPhone.
import os
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from programs import install_program
from pymobiledevice3.lockdown import LockdownClient
from simulator import SimulatedIPhone, SimulatedUsbmuxd

from idevice_configurator import automatic, backups, device
from idevice_configurator.errors import SupervisorError, UnreachableError


@pytest.fixture
def notifications(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder, calls = tmp_path / "notify", tmp_path / "notifications"
    folder.mkdir()
    calls.touch()
    install_program(folder / "notify-send", f'#!/bin/sh\necho "$@" >> "{calls}"\n')
    monkeypatch.setenv("PATH", f"{folder}{os.pathsep}{os.environ['PATH']}")
    return calls


def prepare(iphone: SimulatedIPhone) -> None:
    iphone.backup_source.mkdir()
    (iphone.backup_source / "Manifest.plist").write_bytes(b"manifest")


def answers(monkeypatch: pytest.MonkeyPatch, reachable: set[str | None]) -> list[str | None]:
    """The device answers only at these addresses. None is the search. Returns the addresses that were tried."""
    tried: list[str | None] = []
    connect = device.connect

    @asynccontextmanager
    async def only(udid: str | None = None, *, host: str | None = None) -> AsyncGenerator[LockdownClient]:
        tried.append(host)
        if host not in reachable:
            raise UnreachableError("No device answers.")
        async with connect(udid) as lockdown:
            yield lockdown

    monkeypatch.setattr(device, "connect", only)
    return tried


async def test_the_device_stays_awake_and_the_result_is_saved(
    wifi_iphone: tuple[SimulatedIPhone, str], tmp_path: Path, notifications: Path
) -> None:
    iphone, address = wifi_iphone
    prepare(iphone)
    saved = await automatic.back_up(iphone.udid, address, tmp_path / "backups")
    assert (saved / "Manifest.plist").read_bytes() == b"manifest"
    assert [request["AssertionTypeKey"] for request in iphone.assertions] == ["AMDPowerAssertionTypeWirelessSync"]
    assert "passcode" in notifications.read_text(encoding="utf-8")
    result = automatic.last()
    assert result is not None
    assert result.ended is not None
    assert result.problem == ""


async def test_a_cable_is_preferred_to_the_saved_address(
    iphone: SimulatedIPhone, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, notifications: Path
) -> None:
    del notifications
    prepare(iphone)
    tried = answers(monkeypatch, {None})
    await automatic.back_up(iphone.udid, "192.0.2.1", tmp_path / "backups")
    assert tried == [None]


async def test_a_device_with_another_address_is_searched(
    iphone: SimulatedIPhone, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, notifications: Path
) -> None:
    del notifications
    prepare(iphone)
    tried = answers(monkeypatch, {None})

    attached = device.attached_udids

    async def nothing_attached() -> list[str]:
        monkeypatch.setattr(device, "attached_udids", attached)  # the stand-in for the search uses the cable
        return []

    monkeypatch.setattr(device, "attached_udids", nothing_attached)
    await automatic.back_up(iphone.udid, "192.0.2.1", tmp_path / "backups")
    assert tried == ["192.0.2.1", None]


async def test_all_tries_of_a_backup_share_their_notifications(
    iphone: SimulatedIPhone, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, notifications: Path
) -> None:
    prepare(iphone)
    with monkeypatch.context() as patch:
        answers(patch, set())
        for _ in range(3):
            with pytest.raises(UnreachableError):
                await automatic.back_up(iphone.udid, None, tmp_path / "backups")
    (line,) = notifications.read_text(encoding="utf-8").splitlines()
    assert "15 minutes" in line
    result = automatic.last()
    assert result is not None
    assert result.problem == "No device answers."

    iphone.locked = True  # the device is found now, and only a person near it can continue
    for _ in range(2):
        with pytest.raises(SupervisorError, match="locked"):
            await automatic.back_up(iphone.udid, None, tmp_path / "backups")
    assert len(notifications.read_text(encoding="utf-8").splitlines()) == 2
    assert "passcode" in notifications.read_text(encoding="utf-8").splitlines()[1]

    iphone.locked = False
    await automatic.back_up(iphone.udid, None, tmp_path / "backups")  # the same due backup, now it works
    assert len(notifications.read_text(encoding="utf-8").splitlines()) == 2
    await automatic.back_up(iphone.udid, None, tmp_path / "backups")  # the next due backup
    assert len(notifications.read_text(encoding="utf-8").splitlines()) == 3


async def test_a_device_that_leaves_after_the_request_for_the_passcode_gives_no_other_notification(
    iphone: SimulatedIPhone, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, notifications: Path
) -> None:
    prepare(iphone)
    iphone.locked = True
    with pytest.raises(SupervisorError, match="locked"):
        await automatic.back_up(iphone.udid, None, tmp_path / "backups")
    answers(monkeypatch, set())
    with pytest.raises(UnreachableError):
        await automatic.back_up(iphone.udid, None, tmp_path / "backups")
    (line,) = notifications.read_text(encoding="utf-8").splitlines()
    assert "passcode" in line


async def test_a_backup_that_fails_for_days_gives_one_notification_a_day(
    iphone: SimulatedIPhone, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, notifications: Path
) -> None:
    answers(monkeypatch, set())
    yesterday = datetime.now().astimezone() - timedelta(days=1)
    automatic.save(automatic.Result(yesterday, yesterday, "No device answers.", yesterday))
    for _ in range(2):
        with pytest.raises(UnreachableError):
            await automatic.back_up(iphone.udid, None, tmp_path / "backups")
    assert len(notifications.read_text(encoding="utf-8").splitlines()) == 1


async def test_a_backup_without_any_data_ends(
    iphone: SimulatedIPhone, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, notifications: Path
) -> None:
    del notifications
    prepare(iphone)
    iphone.hold_backup = True
    monkeypatch.setattr(automatic, "SILENCE_SECONDS", 1)
    with pytest.raises(SupervisorError, match="passcode"):
        await automatic.back_up(iphone.udid, None, tmp_path / "backups")
    result = automatic.last()
    assert result is not None
    assert "passcode" in result.problem


async def test_a_connection_that_ends_during_the_backup_is_the_problem(
    wifi_iphone: tuple[SimulatedIPhone, str], tmp_path: Path, notifications: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    del notifications

    async def lost(*_: object, **__: object) -> Path:
        raise ConnectionResetError("The connection ended.")

    monkeypatch.setattr(backups, "create", lost)
    with pytest.raises(ConnectionResetError):
        await automatic.back_up(wifi_iphone[0].udid, wifi_iphone[1], tmp_path / "backups")
    result = automatic.last()
    assert result is not None
    assert result.problem == "The connection ended."


async def test_without_a_name_a_missing_device_is_a_result(
    usbmuxd: SimulatedUsbmuxd, tmp_path: Path, notifications: Path
) -> None:
    del usbmuxd
    with pytest.raises(SupervisorError, match="No device is attached"):
        await automatic.back_up(None, None, tmp_path / "backups")
    assert "due" in notifications.read_text(encoding="utf-8")
    result = automatic.last()
    assert result is not None
    assert "No device is attached" in result.problem


async def test_a_device_that_refuses_to_stay_awake_is_backed_up(
    wifi_iphone: tuple[SimulatedIPhone, str], tmp_path: Path, notifications: Path
) -> None:
    del notifications
    iphone, address = wifi_iphone
    prepare(iphone)
    del iphone.services["com.apple.mobile.assertion_agent"]
    await automatic.back_up(iphone.udid, address, tmp_path / "backups")
    assert iphone.assertions == []


async def test_no_program_for_notifications_is_no_problem(
    iphone: SimulatedIPhone, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    prepare(iphone)
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    await automatic.back_up(iphone.udid, None, tmp_path / "backups")


@pytest.mark.parametrize("content", [b"", b"\xff", b"[]", b"{}", b'{"started": 1}', b'{"started": "x"}'])
def test_a_damaged_result_is_the_same_as_no_result(home: Path, content: bytes) -> None:
    file = home / "state/idevice-configurator/automatic-backup.json"
    file.parent.mkdir(parents=True)
    file.write_bytes(content)
    assert automatic.last() is None
