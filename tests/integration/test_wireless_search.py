# ABOUTME: Tests the search on the network after the last cable is removed. usbmuxd then ends, so nothing answers it.
# ABOUTME: The simulated iPhone cannot announce itself with Bonjour, so the test gives the search its address.
import plistlib
from pathlib import Path

import pytest
from pymobiledevice3.exceptions import DeviceNotFoundError
from pymobiledevice3.lockdown import TcpLockdownClient, create_using_mobdev2
from simulator import SimulatedIPhone
from system import NO_USBMUXD

from idevice_configurator import device
from idevice_configurator.errors import SupervisorError


async def test_a_device_is_found_while_usbmuxd_does_not_run(
    wifi_iphone: tuple[SimulatedIPhone, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    iphone, address = wifi_iphone
    records = tmp_path / "records"
    records.mkdir()
    record = {"HostID": "host", "SystemBUID": "buid", "EscrowBag": b"e"}
    (records / f"{iphone.udid}.plist").write_bytes(plistlib.dumps(record))

    searches: list[str] = []

    async def search(host: str | None, udid: str) -> TcpLockdownClient:
        assert host is None
        searches.append(udid)
        if len(searches) == 1:  # a real search can miss a device that is there
            raise DeviceNotFoundError(udid)
        return await create_using_mobdev2(address, udid, pair_records=records)

    monkeypatch.setattr(device, "create_using_mobdev2", search)
    monkeypatch.setenv("USBMUXD_SOCKET_ADDRESS", NO_USBMUXD)
    async with device.connect(iphone.udid) as lockdown:
        assert lockdown.udid == iphone.udid


async def test_without_a_name_the_missing_usbmuxd_is_an_error(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("USBMUXD_SOCKET_ADDRESS", NO_USBMUXD)
    with pytest.raises(Exception, match="usbmuxd") as error:
        async with device.connect():
            pass
    assert not isinstance(error.value, SupervisorError)
