# ABOUTME: Unit tests for the technical details: how values are named, written and protected.
# ABOUTME: A value that the program does not know must count as private, because "Copy all" can end in a public report.
import plistlib
import struct
from pathlib import Path

import pytest

from idevice_configurator import details
from idevice_configurator.details import Detail


def by_key(found: list[Detail]) -> dict[str, Detail]:
    return {detail.key: detail for detail in found}


def test_known_values_have_a_name_and_a_group() -> None:
    found = by_key(details.describe_values({"HardwareModel": "D17AP", "BasebandVersion": "6.00.00"}, "Device"))
    assert found["HardwareModel"] == Detail("Device", "Board", "HardwareModel", "D17AP", False)
    assert found["BasebandVersion"].group == "Radio"
    assert not found["BasebandVersion"].private


@pytest.mark.parametrize(
    "key",
    [
        "SerialNumber",
        "InternationalMobileEquipmentIdentity",
        "PhoneNumber",
        "UniqueDeviceID",
        "UniqueChipID",
        "WiFiAddress",
        "BluetoothAddress",
        "DeviceName",
        "IntegratedCircuitCardIdentity",
    ],
)
def test_values_that_identify_the_device_or_its_owner_are_private(key: str) -> None:
    (detail,) = details.describe_values({key: "secret"}, "Device")
    assert detail.private


def test_an_unknown_value_keeps_its_name_and_is_private() -> None:
    (detail,) = details.describe_values({"SomethingFromTheNextIOS": "text"}, "Device")
    assert (detail.name, detail.value, detail.private) == ("SomethingFromTheNextIOS", "text", True)


def test_unknown_counters_and_switches_are_not_private() -> None:
    found = by_key(details.describe_values({"NextCounter": 5, "BatterySerialNumber": 6}, "Battery", counters=True))
    assert not found["NextCounter"].private
    assert found["BatterySerialNumber"].private
    (switch,) = details.describe_values({"NextSwitch": True}, "Device")
    assert (switch.value, switch.private) == ("Yes", False)


def test_nested_values_are_listed_one_by_one() -> None:
    values = {"BatteryData": {"DesignCapacity": 3200, "Cells": [1, 2]}, "Infos": [{"PhoneNumber": "1"}], "None": {}}
    found = by_key(details.describe_values(values, "Battery", counters=True))
    assert found["BatteryData.DesignCapacity"].value == "3200 mAh"
    assert found["BatteryData.Cells"].value == "1, 2"
    assert found["Infos.0.PhoneNumber"].private
    assert found["None"].value == "empty"


def test_numbers_have_their_unit() -> None:
    values = {"Temperature": 2950, "InstantAmperage": 2**64 - 500, "Voltage": 4100}
    found = by_key(details.describe_values(values, "Battery", counters=True))
    assert [found[key].value for key in values] == ["29.5 °C", "-500 mA", "4100 mV"]
    (space,) = details.describe_values({"TotalDataCapacity": 128_000_000_000}, "Storage", counters=True)
    assert space.value == "128.0 GB (128000000000)"


def test_binary_values_are_short() -> None:
    found = by_key(details.describe_values({"Short": b"\x01\xff", "Long": bytes(500)}, "Device"))
    assert found["Short"].value == "01ff"
    assert found["Long"].value == "500 bytes"


def test_a_backup_is_described_from_its_files(tmp_path: Path) -> None:
    bag = b"".join(
        tag + struct.pack(">I", 4) + struct.pack(">I", number)
        for tag, number in ((b"VERS", 5), (b"ITER", 10_000), (b"DPIC", 10_000_000))
    )
    manifest = {"IsEncrypted": True, "Version": "10.0", "BackupKeyBag": bag, "Lockdown": {"SerialNumber": "SECRET"}}
    (tmp_path / "Manifest.plist").write_bytes(plistlib.dumps(manifest))
    (tmp_path / "Status.plist").write_bytes(plistlib.dumps({"SnapshotState": "finished", "IsFullBackup": True}))
    (tmp_path / "ab").mkdir()
    (tmp_path / "ab/abcd").write_bytes(bytes(1000))
    found = {detail.name: detail.value for detail in details.backup(tmp_path)}
    assert found["Encrypted"] == "Yes"
    assert found["Format"] == "10.0"
    assert found["Last status"] == "finished"
    assert found["Files on this computer"] == "3"
    assert found["Key iterations"] == "10000000 and 10000"
    assert "SECRET" not in str(found)


def test_a_damaged_or_missing_backup_has_no_details(tmp_path: Path) -> None:
    assert details.backup(tmp_path / "missing") == []
    (tmp_path / "Manifest.plist").write_bytes(b"damaged")
    (tmp_path / "Status.plist").write_bytes(b"damaged")
    assert [detail.name for detail in details.backup(tmp_path)] == ["Files on this computer", "Size on this computer"]


def test_the_versions_of_the_program_are_listed() -> None:
    names = {detail.name for detail in details.versions()}
    assert {"idevice-configurator", "pymobiledevice3", "Python", "System"} <= names


def test_a_part_without_values_gives_no_line() -> None:
    assert details.describe_values({}, "Security") == []


def test_the_harmless_values_of_a_real_iphone_are_not_private() -> None:
    device = {"SupportedDeviceFamilies": [1], "BasebandActivationTicketVersion": "V1"}
    storage = {"NotesUsage": 2_000_000, "AmountRestoreAvailable": 3_000_000_000}
    battery = {"AdapterDetails": {"AdapterVoltage": 9000, "Current": 2220}, "BootVoltage": 4100}
    found = [
        *details.describe_values(device, "Device"),
        *details.describe_values(storage, "Storage", counters=True),
        *details.describe_values(battery, "Battery", counters=True),
    ]
    assert [item.key for item in found if item.private or item.name == item.key] == []
    assert {item.key: item.value for item in found if item.group == "Battery"} == {
        "AdapterDetails.AdapterVoltage": "9000 mV",
        "AdapterDetails.Current": "2220 mA",
        "BootVoltage": "4100 mV",
    }


def test_the_second_sim_and_the_owner_of_a_real_iphone_are_private() -> None:
    values = {
        "IntegratedCircuitCardIdentity2": "89",
        "InternationalMobileSubscriberIdentity2": "230",
        "CarrierBundleInfoArray": [{"MCC": "230"}],
        "NonVolatileRAM": {"fm-account-masked": b"a", "utc-offset": b"1"},
        "BootSessionID": "x",
        "TimeZoneOffsetFromUTC": 3600,
    }
    assert all(item.private for item in details.describe_values(values, "Device"))
